# Testing Guide

This document explains the testing approach for `lldb_rust` and how to create, run, and maintain tests.

## Overview

We use a **Free Monad DSL** built on the `returns` library. Tests are **pure descriptions** that can be interpreted in multiple ways:

| Runner | Purpose |
|--------|---------|
| `LLDBRunner` | Execute against real LLDB |
| `MockRunner` | Run with canned responses (fast, deterministic) |
| `ScriptGenerator` | Generate `.lldb` script files |
| `DryRunner` | Validate test structure without execution |

This separation means:
- Tests are **data**, not imperative code
- Same test works with multiple backends
- Mock tests run instantly (no LLDB startup)
- Generated scripts can be run manually for debugging

## Quick Start

```bash
# Run all tests with mocks (fast)
python3 tests/integration/test_rvec_dsl.py --mock

# Validate test structure
python3 tests/integration/test_rvec_dsl.py --dry-run

# Generate LLDB script
python3 tests/integration/test_rvec_dsl.py --generate test.lldb

# Run against real LLDB (requires: make build)
python3 tests/integration/test_rvec_dsl.py

# Run specific test
python3 tests/integration/test_rvec_dsl.py --mock test_rvec_basic

# List available tests
python3 tests/integration/test_rvec_dsl.py --list
```

## Test Anatomy

```python
from lldb_rust.testing import (
    test, At, Run, Cmd, Check, Passed,
    rvec_output, memory_read,
)

@test
def test_example():
    """Docstring becomes test description."""

    # Setup: breakpoint and run
    _ = yield At("function_name")      # breakpoint set --name function_name
    _ = yield Run()                     # run

    # Execute command, parse output
    vec = yield Cmd("rvec v").tag("my_tag").map(rvec_output)

    # Assertions on parsed data
    _ = yield Check(vec.len == 5, "len should be 5")
    _ = yield Check(vec.ptr != 0, "ptr should be non-zero")

    # Return result
    return Passed("descriptive message")
```

## Instructions Reference

| Instruction | LLDB Equivalent | Description |
|-------------|-----------------|-------------|
| `At("fn")` | `breakpoint set --name fn` | Set breakpoint at function |
| `At("file.rs:42")` | `breakpoint set --file file.rs --line 42` | Set breakpoint at line |
| `Run()` | `run` | Start program |
| `Run("--args")` | `run --args` | Start with arguments |
| `Step("over")` | `thread step-over` | Step over |
| `Step("into")` | `thread step-in` | Step into |
| `Step("out")` | `thread step-out` | Step out |
| `Continue()` | `continue` | Continue execution |
| `Cmd("...")` | `...` | Execute any LLDB command |
| `Check(cond, msg)` | assertion | Assert condition is true |
| `Log("msg")` | `script print(...)` | Log message during test |

## Parsing Command Output

Use `.map(parser)` to transform raw output into structured data:

```python
# Parse rvec output into VecOutput dataclass
vec = yield Cmd("rvec v").tag("get_vec").map(rvec_output)
print(vec.ptr, vec.len, vec.cap, vec.elements)

# Parse memory read into MemoryOutput
mem = yield Cmd("memory read -count 3 -size 8 &v").tag("get_mem").map(memory_read)
print(mem.address, mem.values)  # mem[0], mem[1], etc.

# Parse specific field
length = yield Cmd("rvec v").tag("get_len").map(field("len"))
```

### Available Parsers

| Parser | Returns | Fields |
|--------|---------|--------|
| `rvec_output` | `VecOutput` | `ptr`, `len`, `cap`, `elem_type`, `elements`, `raw` |
| `rstring_output` | `StringOutput` | `ptr`, `len`, `cap`, `content`, `raw` |
| `rstr_output` | `StrOutput` | `ptr`, `len`, `content`, `raw` |
| `memory_read` | `MemoryOutput` | `address`, `values`, `raw` |
| `field("name")` | `Any` | Extract single field by name |
| `contains("pat")` | `bool` | Check if output contains pattern |
| `matches(r"regex")` | `bool` | Check if output matches regex |

## Tagging Commands

**Always tag commands** when using `MockRunner`. Tags provide explicit, non-fragile matching:

```python
# Good: explicit tag
vec = yield Cmd("rvec v").tag("basic_vec").map(rvec_output)
out = yield Cmd("rvec v -b").tag("hexdump_byte")

# Bad: relies on fragile substring matching
vec = yield Cmd("rvec v").map(rvec_output)  # Which "rvec v" response?
```

Mock responses are keyed by tag:

```python
MockRunner({
    "basic_vec": "ptr=0x1000 len=5 cap=8\n[1, 2, 3, 4, 5]",
    "hexdump_byte": "0x1000  01 00 00 00 02 00 00 00",
})
```

## CRUD Operations

### Create a Test

1. **Add test function** in `tests/integration/test_<feature>_dsl.py`:

```python
@test
def test_new_feature():
    """Test description."""
    _ = yield At("test_function")
    _ = yield Run()

    out = yield Cmd("rcommand arg").tag("new_cmd")
    _ = yield Check("expected" in out, "should contain expected")

    return Passed("new feature works")
```

2. **Add to test list**:

```python
ALL_TESTS = [
    # ... existing tests ...
    test_new_feature,
]
```

3. **Add mock response** (if using MockRunner):

```python
MockRunner({
    # ... existing mocks ...
    "new_cmd": "expected output here",
})
```

4. **Run and verify**:

```bash
python3 tests/integration/test_<feature>_dsl.py --mock test_new_feature
python3 tests/integration/test_<feature>_dsl.py --dry-run test_new_feature
```

### Read/List Tests

```bash
# List all tests with descriptions
python3 tests/integration/test_rvec_dsl.py --list

# Validate structure (shows instruction count)
python3 tests/integration/test_rvec_dsl.py --dry-run

# Generate script to see LLDB commands
python3 tests/integration/test_rvec_dsl.py --generate /tmp/test.lldb
cat /tmp/test.lldb
```

### Update a Test

1. **Modify the test function** - change commands, checks, or flow
2. **Update mock responses** if command tags changed
3. **Run validation**:

```bash
# Check structure is valid
python3 tests/integration/test_rvec_dsl.py --dry-run test_name

# Run with mocks
python3 tests/integration/test_rvec_dsl.py --mock test_name

# Run against real LLDB if needed
python3 tests/integration/test_rvec_dsl.py test_name
```

### Delete a Test

1. **Remove from `ALL_TESTS` list**
2. **Remove the `@test` function**
3. **Remove associated mock responses**

## Writing Good Tests

### Do

```python
@test
def test_rvec_bounds_check():
    """Test xv reports out-of-bounds access."""
    _ = yield At("test_vec")
    _ = yield Run()

    # Get vec length first
    vec = yield Cmd("rvec v").tag("get_vec").map(rvec_output)

    # Try accessing beyond length
    out = yield Cmd(f"xv v {vec.len + 10}").tag("oob_access")
    _ = yield Check("out of bounds" in out, "should report out of bounds")

    return Passed()
```

- ✓ Clear description
- ✓ Tagged commands
- ✓ Parsed output for type safety
- ✓ Meaningful check messages
- ✓ Cross-references values (vec.len)

### Don't

```python
@test
def test_stuff():
    _ = yield At("main")
    _ = yield Run()
    out = yield Cmd("rvec v")  # No tag!
    _ = yield Check("5" in out, "")  # Vague check, empty message
    return Passed()
```

- ✗ Vague name and no description
- ✗ No tag (fragile mock matching)
- ✗ No parsing (string matching is brittle)
- ✗ Empty check message (hard to debug failures)

## Test Organization

```
tests/
├── unit/                    # Pure Python tests (no LLDB)
│   ├── test_result.py       # Result monad
│   ├── test_helpers.py      # Helper functions
│   └── ...
├── integration/             # LLDB integration tests
│   ├── test_rvec_dsl.py     # Vec command tests
│   ├── test_rstring_dsl.py  # String command tests
│   └── ...
└── __init__.py
```

### Creating a New Test File

```python
#!/usr/bin/env python3
"""Tests for <feature>."""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from lldb_rust.testing import (
    test, At, Run, Cmd, Check, Step, Continue, Log, Passed, Failed,
    LLDBRunner, ScriptGenerator, MockRunner, DryRunner,
    rvec_output, rstring_output, memory_read,
)

# Tests
@test
def test_feature_basic():
    ...

@test
def test_feature_edge_case():
    ...

ALL_TESTS = [
    test_feature_basic,
    test_feature_edge_case,
]

# CLI (copy from test_rvec_dsl.py)
def main():
    ...

if __name__ == "__main__":
    main()
```

## Adding a New Parser

When adding support for a new command, create a parser in `lldb_rust/testing/parsers.py`:

```python
@dataclass
class NewCommandOutput:
    """Parsed output from rnewcmd."""
    field1: int
    field2: str
    raw: str = ""

def newcmd_output(output: str) -> NewCommandOutput:
    """
    Parse rnewcmd command output.

    Example input:
        field1=42 field2="hello"
    """
    field1 = _extract_int(output, r'field1=(\d+)')
    field2 = _extract_str(output, r'field2="([^"]*)"')

    if field1 is None:
        raise ValueError(f"Could not parse: {output[:100]}")

    return NewCommandOutput(
        field1=field1,
        field2=field2 or "",
        raw=output,
    )
```

Then export in `__init__.py`:

```python
from .parsers import newcmd_output, NewCommandOutput
```

## Debugging Tests

### Test fails with MockRunner

1. Check tag matches between test and mock responses
2. Check mock response format matches what parser expects
3. Run with `--dry-run` to see instruction flow

### Test fails with LLDBRunner

1. Generate script: `--generate /tmp/debug.lldb`
2. Run manually: `lldb binary -s /tmp/debug.lldb`
3. Step through to see actual output
4. Update test or mock to match reality

### Parser fails

1. Run command manually in LLDB
2. Compare output format to parser expectations
3. Update regex patterns in parser

## Makefile Integration

```makefile
# Run all DSL tests with mocks
test-dsl:
	python3 tests/integration/test_rvec_dsl.py --mock

# Validate test structure
test-dsl-validate:
	python3 tests/integration/test_rvec_dsl.py --dry-run

# Run against real LLDB
test-dsl-lldb: build
	python3 tests/integration/test_rvec_dsl.py
```

## Equivalence Testing

Equivalence tests verify our custom commands produce the same values as raw LLDB commands. Use the normalization layer to compare outputs:

### Normalization Functions

| Function | Input | Output |
|----------|-------|--------|
| `wrap(VecOutput)` | Parsed rvec output | `{ptr, len, cap, data, type}` |
| `wrap(StringOutput)` | Parsed rstring output | `{ptr, len, cap, data, type}` |
| `wrap(StrOutput)` | Parsed rstr output | `{ptr, len, data, type}` |
| `wrap(SliceOutput)` | Parsed rslice output | `{ptr, len, data, type}` |
| `wrap(BoxOutput)` | Parsed rbox output | `{ptr, type, is_fat, data, len?}` |
| `wrap(StructOutput)` | Parsed rstruct output | `{ptr, size, type, fields}` |
| `wrap_memory_as_vec(mem)` | MemoryOutput | `{ptr, len, cap}` |
| `wrap_memory_as_string(mem)` | MemoryOutput | `{ptr, len, cap}` |
| `wrap_memory_as_slice(mem)` | MemoryOutput | `{ptr, len}` |
| `wrap_memory_as_str(mem)` | MemoryOutput | `{ptr, len}` |

### Equivalence Test Pattern

```python
from lldb_rust.testing import wrap, wrap_memory_as_vec

@test
def test_rvec_equiv():
    """Test rvec output equals normalized memory layout."""
    _ = yield At("test_vec")
    _ = yield Run()

    # Get structured output from our command
    vec = yield Cmd("rvec v").tag("equiv_vec").map(rvec_output)

    # Get raw memory layout (Vec: ptr, len, cap as 8-byte values)
    mem = yield Cmd("memory read -count 3 -format x -size 8 &v").tag("equiv_mem").map(memory_read)

    # Normalize LLDB output to match our format
    raw_data = wrap_memory_as_vec(mem)

    # Compare - can access vec fields directly or use wrap(vec)
    _ = yield Check(vec.ptr == raw_data["ptr"], "ptr mismatch")
    _ = yield Check(vec.len == raw_data["len"], "len mismatch")
    _ = yield Check(vec.cap == raw_data["cap"], "cap mismatch")

    return Passed("equivalence test")
```

### Memory Layouts

The `wrap_memory_as_*` functions interpret raw memory as Rust type layouts:

| Type | Layout (64-bit) |
|------|-----------------|
| `Vec<T>` | `[ptr: 8, len: 8, cap: 8]` |
| `String` | Same as `Vec<u8>` |
| `&[T]` | `[ptr: 8, len: 8]` (fat pointer) |
| `&str` | Same as `&[u8]` |

## Philosophy

1. **Tests are data** - Not imperative scripts, but descriptions
2. **Parse, don't match** - Use structured output, not string contains
3. **Tag explicitly** - No fragile substring matching
4. **Cross-reference** - Verify our output matches raw LLDB
5. **Multiple backends** - Same test validates in different ways

## LLDB Idiosyncrasies

When writing tests against real LLDB, be aware of these quirks:

### Type Name Representation

LLDB without the Rust plugin shows C-style types instead of Rust types:

| Rust Type | LLDB Shows | Notes |
|-----------|------------|-------|
| `i32` | `int` | Primitives map to C types |
| `u32` | `unsigned int` | Note the space! |
| `Box<i32>` | `int *` | Thin boxes lose wrapper |
| `Box<str>` | Full Rust type | Fat boxes preserve type |
| `Vec<i32>` | `alloc::vec::Vec<int, ...>` | Includes allocator |

### Parser Implications

- Type names may have spaces: `unsigned int`, not just `u32`
- Namespaces appear: `test_harness::Person`, not just `Person`
- Pointer markers appear: `Person *` for references

### Arguments vs Locals

`rvars` by default shows only locals. Function parameters require `-a`:

```python
# Wrong - 'v' is an argument, won't appear
out = yield Cmd("rvars").tag("vars")

# Correct - include arguments
out = yield Cmd("rvars -a").tag("vars")
```

### Breakpoint Timing

At function entry, variables may not be fully initialized. Step forward if needed:

```python
_ = yield At("test_func")
_ = yield Run()
_ = yield Step("over")  # Now locals are set up
out = yield Cmd("rvars -a")
```

### Box Type Detection

For thin boxes (`Box<i32>`), LLDB shows just `int *`. To get the inner type:
- Use `q.pointee_type()` which returns `"int"`
- Map C types to Rust: `"int"` → `"i32"`

See ADR-004 in ARCHITECTURE.md for full details.

### Struct Output Format

Our `rstruct` command prefixes output with the variable name:

```
p: test_harness::Person * @ 0x16fdfefd8 (8 bytes) {
  name: String = ...
  age: unsigned int = 30
}
```

Parsers must handle:
- Optional `varname:` prefix
- Namespace prefixes (`test_harness::`)
- Pointer suffix (` *`)
- Multi-word types (`unsigned int`)

### Transcript on Failure

The `LLDBRunner` captures a transcript of all commands and outputs. On failure, display it:

```python
if hasattr(result, 'output') and result.output:
    print(result.output)
```

This shows exactly what LLDB received and returned, invaluable for debugging.
