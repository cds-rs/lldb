# lldb_rust/command_spec.py
"""Command specifications with co-located metadata and LLDB equivalents.

Each command spec contains:
- description: What the command does
- lldb_equiv: Template for equivalent raw LLDB commands
- test_setup: LLDB commands to reach testable state
- test_sym: Symbol to test with
- expected_fields: Fields that must match between our output and LLDB equiv
"""

from dataclasses import dataclass, field
from typing import List, Dict, Optional


@dataclass
class CommandSpec:
    """Specification for a command with testable LLDB equivalent."""
    name: str                           # Command name (e.g., "rvec")
    description: str                    # What the command does
    lldb_equiv: str                     # LLDB equivalent template
    test_setup: List[str]               # LLDB commands to reach test state
    test_sym: str                       # Symbol to test with
    expected_fields: List[str]          # Fields that must match
    category: str = "types"             # Command category

    def format_equiv(self, **kwargs) -> str:
        """Format LLDB equivalent with actual values."""
        return self.lldb_equiv.format(**kwargs)


# ============================================================================
# Command Specifications
# ============================================================================

RVEC_SPEC = CommandSpec(
    name="rvec",
    description="Inspect Vec<T> - pointer, length, capacity, and element preview",
    lldb_equiv="""\
# Vec<T> memory layout (24 bytes on 64-bit):
# Note: Field order may vary by platform/ABI. Use memory read to inspect.
memory read -count 3 -format x -size 8 &{sym}
# Typical layout for function parameters on ARM64:
#   [0] = len (element count)
#   [1] = ptr (heap allocation address)
#   [2] = cap (allocated capacity)

# Alternative: navigate through debug info (more reliable)
expr -R -- {sym}

# Read element data (substitute actual ptr, count, elem_size)
memory read -count <len> -format x -size <elem_size> <ptr>
""",
    test_setup=[
        "breakpoint set --name test_vec",
        "run",
    ],
    test_sym="v",
    expected_fields=["ptr", "len", "cap"],
)

RSTRING_SPEC = CommandSpec(
    name="rstring",
    description="Inspect String - pointer, length, capacity, and UTF-8 content",
    lldb_equiv="""\
# Get String fields (same layout as Vec<u8>)
expr -R -- ((uintptr_t*)&{sym})[0]
# ^^^ ptr: address of UTF-8 data

expr -R -- ((uintptr_t*)&{sym})[1]
# ^^^ cap: allocated capacity

expr -R -- ((uintptr_t*)&{sym})[2]
# ^^^ len: byte length

# Read string content
memory read -count {len} -format c {ptr}
""",
    test_setup=[
        "breakpoint set --name test_string",
        "run",
    ],
    test_sym="s",
    expected_fields=["ptr", "len", "cap"],
)

RSTR_SPEC = CommandSpec(
    name="rstr",
    description="Inspect &str - fat pointer (ptr + len) and UTF-8 content",
    lldb_equiv="""\
# Get &str fields (fat pointer: ptr, len)
expr -R -- ((uintptr_t*)&{sym})[0]
# ^^^ ptr: address of UTF-8 data

expr -R -- ((uintptr_t*)&{sym})[1]
# ^^^ len: byte length

# Read string content
memory read -count {len} -format c {ptr}
""",
    test_setup=[
        "breakpoint set --name test_str",
        "run",
    ],
    test_sym="s",
    expected_fields=["ptr", "len"],
)

RSLICE_SPEC = CommandSpec(
    name="rslice",
    description="Inspect &[T] - fat pointer (ptr + len) and elements",
    lldb_equiv="""\
# Get slice fields (fat pointer: ptr, len)
expr -R -- ((uintptr_t*)&{sym})[0]
# ^^^ ptr: address of elements

expr -R -- ((uintptr_t*)&{sym})[1]
# ^^^ len: number of elements

# Read elements
memory read -count {len} -format x -size {elem_size} {ptr}
""",
    test_setup=[
        "breakpoint set --name test_slice",
        "run",
    ],
    test_sym="s",
    expected_fields=["ptr", "len"],
)

RBOX_SPEC = CommandSpec(
    name="rbox",
    description="Inspect Box<T> - pointer and dereferenced content",
    lldb_equiv="""\
# Get Box pointer (thin pointer for sized types)
expr -R -- (uintptr_t){sym}
# ^^^ ptr: address of heap allocation

# For fat Box (Box<str>, Box<[T]>):
expr -R -- ((uintptr_t*)&{sym})[0]
# ^^^ ptr

expr -R -- ((uintptr_t*)&{sym})[1]
# ^^^ len (for unsized types)

# Read content
memory read {ptr}
""",
    test_setup=[
        "breakpoint set --name test_box",
        "run",
    ],
    test_sym="b",
    expected_fields=["ptr"],
)

RSTRUCT_SPEC = CommandSpec(
    name="rstruct",
    description="Inspect struct - recursively show all fields",
    lldb_equiv="""\
# Show struct with full depth
frame variable -R {sym}
# or
expr -R -- {sym}
""",
    test_setup=[
        "breakpoint set --name test_struct",
        "run",
    ],
    test_sym="p",
    expected_fields=[],  # Struct fields vary, check existence only
)

RVARS_SPEC = CommandSpec(
    name="rvars",
    description="Show all frame variables with Rust-aware formatting",
    lldb_equiv="""\
# List all frame variables
frame variable

# With full expansion
frame variable -R
""",
    test_setup=[
        "breakpoint set --name test_vec",
        "run",
    ],
    test_sym="",  # No specific symbol
    expected_fields=[],
)

RINSPECT_SPEC = CommandSpec(
    name="rinspect",
    description="Auto-detect type and dispatch to appropriate command",
    lldb_equiv="""\
# Get type name
expr -R -- {sym}
# Then use appropriate command based on type
""",
    test_setup=[
        "breakpoint set --name test_vec",
        "run",
    ],
    test_sym="v",
    expected_fields=[],
)

# Registry of all specs
COMMAND_SPECS: Dict[str, CommandSpec] = {
    "rvec": RVEC_SPEC,
    "rstring": RSTRING_SPEC,
    "rstr": RSTR_SPEC,
    "rslice": RSLICE_SPEC,
    "rbox": RBOX_SPEC,
    "rstruct": RSTRUCT_SPEC,
    "rvars": RVARS_SPEC,
    "rinspect": RINSPECT_SPEC,
}


def get_spec(cmd_name: str) -> Optional[CommandSpec]:
    """Get command spec by name."""
    return COMMAND_SPECS.get(cmd_name)
