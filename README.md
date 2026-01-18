# lldb_rust

Custom LLDB commands for debugging Rust programs. Inspect `Vec`, `String`, `&str`, `Box`, slices, and structs without fighting LLDB's type system.

**Features:**
- Type-aware inspection of Rust collections and smart pointers
- Snapshot history with diff support to track mutations
- Watchpoints that trigger on reallocation
- Session recording for shareable, literate debugging

**[Tutorial](tutorial/shapes/README.md)** — Walkthrough of inspecting structs, watching Vec reallocation, and saving sessions.

## Installation

### Full (LLDB commands + CLI)

```bash
git clone git@github.com:cds-rs/lldb.git ~/.lldb
ln -s ~/.lldb/dot_lldbinit ~/.lldbinit
pip install -e ~/.lldb
```

### CLI only (session runner)

> ⚠️ **Untested** — The session runner needs work and may not function correctly.

```bash
pip install git+https://github.com/cds-rs/lldb.git
```

This installs just the `rsession` command for replaying saved debug sessions.

## Commands

> **Version 0.x** — API is unstable. Command names, flags, and output formats may change as we experiment with the UX.

### Rust Type Inspection

| Command | Description |
|---------|-------------|
| `rstr <sym>` | Inspect `&str` |
| `rstring <sym>` | Inspect `String` |
| `rvec <sym>` | Inspect `Vec<T>` |
| `rslice <sym>` | Inspect `&[T]` |
| `rbox <sym>` | Inspect `Box<T>` |
| `rstruct <sym>` | Inspect struct (recursive field display) |
| `rinspect <sym>` | Auto-detect known types (Vec, String, &str, Box, slices) |

### Format Flags (LLDB-style)

All type commands support hexdump output via format flags:

| Flag | Size | Description |
|------|------|-------------|
| (none) | - | Summary with element preview |
| `-b` | 8-bit | Byte hexdump |
| `-h` | 16-bit | Half-word hexdump |
| `-w` | 32-bit | Word hexdump |
| `-g` | 64-bit | Giant (double-word) hexdump |

All hexdump modes include an ASCII column.

#### Examples

```
(lldb) rstr greeting
greeting: &str ptr=0x100003f50 len=13 (type_info)
"hello, world!"

(lldb) rvec numbers
numbers: Vec<i32> ptr=0x600000004000 len=5 cap=8 (type_info)
[1, 2, 3, 4, 5]

(lldb) rvec numbers -b
numbers: Vec<i32> ptr=0x600000004000 len=5 cap=8 (type_info)
0x600000004000  01 00 00 00 02 00 00 00 03 00 00 00 04 00 00 00   ................
0x600000004010  05 00 00 00                                       ....

(lldb) rvec numbers -w
numbers: Vec<i32> ptr=0x600000004000 len=5 cap=8 (type_info)
0x600000004000  00000001 00000002 00000003 00000004               ................
0x600000004010  00000005                                          ....

(lldb) rinspect mystery_var
[vec: alloc::vec::Vec<i32>]
mystery_var: Vec<i32> ptr=0x600000004000 len=5 cap=8 (type_info)
[1, 2, 3, 4, 5]
```

### Diff Support

Track changes to `Vec` and `String` over time with `--diff`:

```
(lldb) rvec v
v: Vec<i32> ptr=0x600000004000 len=3 cap=4 (type_info)
[1, 2, 3]

(lldb) # ... program mutates v ...
(lldb) rvec v
v: Vec<i32> ptr=0x600000008000 len=5 cap=8 (type_info)
[1, 2, 3, 4, 5]

(lldb) rvec v --diff

--- Vec diff ---
old: ptr=0x600000004000 len=3 cap=4
     [1, 2, 3]
new: ptr=0x600000008000 len=5 cap=8
     [1, 2, 3, 4, 5]
  ptr: 0x600000004000 -> 0x600000008000  [reallocated]
  len: 3 -> 5  (+2)
  cap: 4 -> 8  (+4)
```

Snapshots are kept in history (deduplicated). `--diff` compares the last two unique states.

### Watchpoints

Watch for reallocations using `--watch` flag:

| Flag/Command | Description |
|--------------|-------------|
| `rvec v --watch` | Watch `Vec` pointer for reallocation |
| `rstring s --watch` | Watch `String` pointer for reallocation |
| `rvec v --nowatch` | Remove watchpoint |
| `rwatch <sym>` | Generic watchpoint on variable address |
| `rwatchdel [id]` | Delete watchpoint(s) |

```
(lldb) rvec buffer --watch
buffer: Vec<u8> ptr=0x600000004000 len=10 cap=16 (type_info)
[72, 101, 108, 108, 111, ...]
Watchpoint 1 set on ptr @ 0x16fdfd000 (use `rvec buffer --diff` after hit)

(lldb) c
Process resuming...

Vec 'buffer' pointer changed - run `rvec buffer --diff`

Watchpoint 1 hit:
old value: 0x600000004000
new value: 0x600000010000
```

### Vec Element Access

```
(lldb) xv my_vec        # element 0
(lldb) xv my_vec 3      # element 3
(lldb) xv my_vec 0 5    # elements 0..5
```

### Memory Commands

Raw memory inspection:

| Command | Description |
|---------|-------------|
| `mem <expr>` | Read 64 bytes as hex |
| `memb <expr>` | Read as bytes |
| `memw <expr>` | Read as words (u64) |
| `memd <expr>` | Read as dwords (u32) |
| `mems <expr>` | Read as string (alias) |

### Navigation Commands

Recording-enabled navigation (auto-record to session):

| Command | Alias | Description |
|---------|-------|-------------|
| `rn` | `n` | Step over |
| `rs` | `s` | Step into |
| `rc` | `c` | Continue |
| `ro` | `finish` | Step out |
| `rni` | `ni` | Step over instruction |
| `rsi` | `si` | Step into instruction |

### Helper Commands

| Command | Description |
|---------|-------------|
| `rup [n]` | Step out to user code (skip stdlib), n=frame limit |

### Lifecycle Tracing

Trace variable changes through execution:

| Command | Description |
|---------|-------------|
| `rtraceo <sym>` | Trace with step-over |
| `rtracei <sym>` | Trace with step-into |

Generates DOT files for visualization of variable state changes.

### Session Recording

**A debug session tells a story.** Sometimes it answers a question. Sometimes it uncovers a bug. Either way, you should be rewarded by being able to share it.

Sessions can be:
1. **Auto-recorded** - type commands and navigation auto-record as you debug
2. **Saved** as markdown files (with source context) and LLDB scripts
3. **Replayed** from the command line for full reproducibility

#### Recording (inside LLDB)

Type commands (`rvec`, `rstring`, etc.) and navigation commands (`rn`, `rs`, `rc`, `ro`) auto-record to the session. Just debug, then save.

| Command | Description |
|---------|-------------|
| `rshow` | Show recorded steps |
| `rsave [name]` | Save as `.md` and `.lldb` to `.debug/sessions/` |
| `rclear` | Clear recorded steps |

```
(lldb) rvec buffer
buffer: Vec<u8> ptr=0x600000004000 len=10 cap=16 (type_info)
[72, 101, 108, 108, 111, ...]

(lldb) rn
... step over ...

(lldb) rvec buffer --diff
...

(lldb) rsave vec-growth
Saved 3 steps:
  .debug/sessions/vec-growth.md
  .debug/sessions/vec-growth.lldb
```

#### Session File Format

Sessions are markdown with YAML frontmatter and source context:

```markdown
---
title: vec-growth
build: cargo build
binary: target/debug/my_crate
setup: []
recorded: 2026-01-29T12:24:38
---

## Step 1: `rvec buffer` @ main.rs:28

**Why:** Inspect Vec<T> to see pointer, length, capacity, and elements

**Source:**
\`\`\`rust
   26      fn main() {
   27          let mike = Monster::new("Mike", 23, Power::Air);
-> 28          let mut victor = vec![9_u32, 8, 7, 6];
   29          println!("victor: {victor:?}");
\`\`\`

**Output:**
\`\`\`
buffer: Vec<u8> ptr=0x600000004000 len=10 cap=16
[72, 101, 108, 108, 111, ...]
\`\`\`

<details>
<summary>LLDB equivalent</summary>
...
</details>
```

#### Replaying Sessions (from shell)

After installing with `pip install -e ~/.lldb`:

```bash
# Run session interactively
rsession run .debug/sessions/investigating-vec-reallocation.md

# Run in batch mode (no interaction)
rsession run session.md --batch

# List sessions in current project
rsession list

# View session output without running LLDB
rsession view session.md
```

Interactive mode:
```
$ rsession run .debug/sessions/vec-demo.md

============================================================
Session: Investigating Vec reallocation
============================================================

Building: cargo build
    Finished dev [unoptimized + debuginfo] target(s)

Loading: target/debug/my_crate

Setting up:
  [1] breakpoint set --file main.rs --line 15
  [2] run

------------------------------------------------------------
Session: Investigating Vec reallocation
------------------------------------------------------------

Commands: [Enter] run step, [s] skip, [n] next, [p] prev
          [i] interactive LLDB, [l] list steps, [q] quit

Step 1/3: rvec buffer
  Why: Inspect Vec<T> to see pointer, length, capacity...

[Enter] run, [s] skip, [i] interactive, [l] list, [q] quit:
```

#### Project Structure

Sessions are stored with the project:

```
my-rust-project/
├── Cargo.toml
├── src/
└── .debug/
    └── sessions/
        ├── vec-reallocation.md
        └── string-corruption.md
```

Share sessions in bug reports, documentation, or teaching materials. The LLDB equivalents help others learn what's happening under the hood.

## Architecture

Built with a hexagonal architecture separating LLDB specifics from core logic:

- **Ports/Adapters** - Abstract LLDB API behind clean interfaces
- **Result monad** - Composable error handling with debug context
- **Session writer** - Accumulates steps for literate debugging export
- **Unified command builder** - Single factory composes read + format + display + session

## License

[MIT](LICENSE)

