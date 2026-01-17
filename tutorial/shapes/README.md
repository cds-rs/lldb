# Tutorial: Debugging Rust with lldb_rust

This tutorial walks through inspecting Rust types, watching for Vec reallocation, and saving a debug session.

## Setup

```bash
cd tutorial/shapes
cargo build
```

## Start LLDB

```bash
lldb target/debug/rs-hours
```

You should see:
```
lldb_rust: 29 commands (hexagonal)
```

## Set breakpoint and run

```
(lldb) b main
Breakpoint 1: 2 locations.
(lldb) run
(lldb) rc
(lldb) rc
```

The first `rc` gets past the assembly-level `main`, the second reaches Rust's `main` at line 27:
```rust
fn main() {
    let mike = Monster::new("Mike", 23, Power::Air);
```

## Step through code

Use `rn` (step over) to execute lines:

```
(lldb) rn
(lldb) rn
```

Now at line 30 where the Vec is created.

## Inspect a struct

```
(lldb) rstruct mike
mike: rs_hours::Monster @ 0x16fdfd920 (32 bytes) {
  name: String = String len=4 "Mike"
  age: unsigned char = 23
  power: rs_hours::Power = 2
}
```

## Inspect and watch a Vec

Step to line 31 where `vic` exists, then:

```
(lldb) rvec vic --watch -d
vic: Vec<unsigned int> ptr=0x100a91d60 len=4 cap=4 (type_info)
[9, 8, 7, 6]
watch: vic (wp #1)
display: vic (hook #2)
```

The `--watch` flag sets a watchpoint on the Vec's pointer. The `-d` flag enables auto-display after each step.

## Inspect a slice

```
(lldb) rslice slice
slice: &[u32] ptr=0x100a91d68 len=2 (type_info)
[7, 6]
```

## Catch reallocation

Step until line 36 (`vic.push(255)`), then step over it:

```
(lldb) rn

Vec 'vic' pointer changed - run `rvec vic --diff`

Watchpoint 1 hit:
old value: 4
new value: 8
```

The watchpoint caught the reallocation! You're now inside the allocator. Use `rup` to step back to user code:

```
(lldb) rup
Stopped at user code: rs_hours::main
  main.rs:39
```

## See the reallocated Vec

```
(lldb) rvec vic
vic: Vec<unsigned int> ptr=0x100a91270 len=5 cap=8 (type_info)
[9, 8, 7, 6, 255]
```

The pointer changed, capacity grew from 4 to 8, and the new element is there.

## Save the session

```
(lldb) rsave demo
Saved 24 steps:
  .debug/sessions/demo.md
  .debug/sessions/demo.lldb
```

The session is saved as:
- `demo.md` — Markdown with source context (shareable documentation)
- `demo.lldb` — Script to replay the session

## Command summary

| Command | Description |
|---------|-------------|
| `rc` | Continue to next breakpoint |
| `rn` | Step over |
| `rstruct <sym>` | Inspect struct fields |
| `rvec <sym>` | Inspect Vec |
| `rslice <sym>` | Inspect slice |
| `--watch` | Set watchpoint on pointer |
| `-d` | Auto-display after each step |
| `rup` | Step out to user code |
| `rsave [name]` | Save session |
