# lldb_rust/testing/parsers.py
"""
Output parsers for LLDB commands.

Transform raw string output into structured, typed data.
Used with Cmd(...).map(parser).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Any, Callable, Optional

from returns.result import Result, Success, Failure, safe
from returns.maybe import Maybe, Some, Nothing


# ============================================================================
# Regex Patterns (documented with re.VERBOSE)
# ============================================================================

# Matches: ptr=0x10065ddc0
PTR_PATTERN = re.compile(r'''
    ptr=                    # literal "ptr="
    (0x[0-9a-fA-F]+)        # capture group: hex address
''', re.VERBOSE)

# Matches: len=5
LEN_PATTERN = re.compile(r'''
    len=                    # literal "len="
    (\d+)                   # capture group: decimal digits
''', re.VERBOSE)

# Matches: cap=8
CAP_PATTERN = re.compile(r'''
    cap=                    # literal "cap="
    (\d+)                   # capture group: decimal digits
''', re.VERBOSE)

# Matches: Vec<unsigned int> -> captures "unsigned int"
VEC_TYPE_PATTERN = re.compile(r'''
    Vec<                    # literal "Vec<"
    ([^>]+)                 # capture group: everything until >
    >                       # literal ">"
''', re.VERBOSE)

# Matches: Box<i32> -> captures "i32"
BOX_TYPE_PATTERN = re.compile(r'''
    Box<                    # literal "Box<"
    ([^>]+)                 # capture group: inner type
    >                       # literal ">"
''', re.VERBOSE)

# Matches: &[u32] -> captures "u32"
SLICE_TYPE_PATTERN = re.compile(r'''
    &\[                     # literal "&["
    ([^\]]+)                # capture group: element type
    \]                      # literal "]"
''', re.VERBOSE)

# Matches element list on its own line: [1, 2, 3, 4, 5]
# Must be at end of output to avoid matching type syntax like &[u32]
ELEMENT_LIST_PATTERN = re.compile(r'''
    \[                      # literal "["
    (                       # capture group: comma-separated elements
        \d+                 # first element (digits)
        (?:\s*,\s*\d+)*     # followed by zero or more ", digit" pairs
        (?:\s*,\s*\.\.\.)?  # optional trailing ", ..."
    )
    \]                      # literal "]"
    \s*$                    # optional whitespace, then end of string
''', re.VERBOSE)

# Matches: "hello world" -> captures "hello world"
QUOTED_STRING_PATTERN = re.compile(r'''
    "                       # opening quote
    ([^"]*)                 # capture group: string content (no quotes)
    "                       # closing quote
''', re.VERBOSE)

# Matches: 0x16fdfda18: (start of memory dump line)
MEMORY_ADDR_PATTERN = re.compile(r'''
    (0x[0-9a-fA-F]+)        # capture group: hex address
    :                       # literal colon
''', re.VERBOSE)

# Matches hex values in memory dump: 0x0000000000000005
MEMORY_VALUE_PATTERN = re.compile(r'''
    0x                      # literal "0x"
    ([0-9a-fA-F]+)          # capture group: hex digits
''', re.VERBOSE)

# Matches struct header: "Person @ 0x... (72 bytes)" or "p: test_harness::Person * @ 0x... (8 bytes)"
STRUCT_HEADER_PATTERN = re.compile(r'''
    (?:\w+:\s*)?            # optional "varname: " prefix
    ([\w:*\s]+?)            # capture group 1: type name (may include ::, *, spaces)
    \s*@\s*                 # " @ " with optional whitespace
    (0x[0-9a-fA-F]+)        # capture group 2: hex address
    \s*                     # optional whitespace
    \(                      # literal "("
    (\d+)                   # capture group 3: size in bytes
    \s*bytes?               # " bytes" or " byte"
    \)                      # literal ")"
''', re.VERBOSE)

# Matches struct field: "  name: String = value" or "  location: Point {"
# Type can have spaces (e.g., "unsigned int") or be complex (e.g., "Vec<int, alloc::...>")
STRUCT_FIELD_PATTERN = re.compile(r'''
    ^\s+                    # line start + leading whitespace
    (\w+)                   # capture group 1: field name
    :\s+                    # colon + whitespace
    (.+?)                   # capture group 2: type name (non-greedy)
    \s+                     # whitespace before = or {
    (?:                     # non-capturing group for alternatives:
        =\s*(.+)            #   capture group 3: "= value"
        |                   #   OR
        (\{)                #   capture group 4: "{" for nested struct
    )
    $                       # end of line
''', re.VERBOSE | re.MULTILINE)


# ============================================================================
# Parsed Output Types
# ============================================================================

@dataclass
class VecOutput:
    """Parsed rvec output."""
    ptr: int
    len: int
    cap: int
    elem_type: str = ""
    elements: List[Any] = field(default_factory=list)
    raw: str = ""


@dataclass
class StringOutput:
    """Parsed rstring output."""
    ptr: int
    len: int
    cap: int
    content: str = ""
    raw: str = ""


@dataclass
class StrOutput:
    """Parsed rstr output."""
    ptr: int
    len: int
    content: str = ""
    raw: str = ""


@dataclass
class MemoryOutput:
    """Parsed memory read output."""
    address: int
    values: List[int]
    raw: str = ""

    def __getitem__(self, idx: int) -> int:
        return self.values[idx]

    def __contains__(self, value: int) -> bool:
        return value in self.values


@dataclass
class SliceOutput:
    """Parsed rslice output."""
    ptr: int
    len: int
    elem_type: str = ""
    elements: List[Any] = field(default_factory=list)
    raw: str = ""


@dataclass
class BoxOutput:
    """Parsed rbox output."""
    ptr: int
    inner_type: str = ""
    len: Optional[int] = None  # Only for fat pointers
    is_fat: bool = False
    value: Any = None  # Parsed value for thin boxes
    raw: str = ""


@dataclass
class StructField:
    """A parsed struct field."""
    name: str
    type_name: str
    value: str


@dataclass
class StructOutput:
    """Parsed rstruct output."""
    type_name: str
    address: int
    size: int
    fields: List[StructField] = field(default_factory=list)
    raw: str = ""


# ============================================================================
# Parser Functions
# ============================================================================

def rvec_output(output: str) -> VecOutput:
    """
    Parse rvec command output.

    Example input:
        v: Vec<unsigned int> ptr=0x10065ddc0 len=5 cap=5 (type_info)
        [1, 2, 3, 4, 5]
    """
    ptr = _extract_match(PTR_PATTERN, output, int, base=16)
    len_ = _extract_match(LEN_PATTERN, output, int)
    cap = _extract_match(CAP_PATTERN, output, int)
    elem_type = _extract_match(VEC_TYPE_PATTERN, output, str) or ""

    if ptr is None or len_ is None or cap is None:
        raise ValueError(f"Could not parse rvec output: {output[:200]}")

    elements = _parse_element_list(output)

    return VecOutput(
        ptr=ptr, len=len_, cap=cap,
        elem_type=elem_type, elements=elements, raw=output,
    )


def rstring_output(output: str) -> StringOutput:
    """
    Parse rstring command output.

    Example input:
        s: String ptr=0x100604060 len=12 cap=12 (type_info)
        "owned string"
    """
    ptr = _extract_match(PTR_PATTERN, output, int, base=16)
    len_ = _extract_match(LEN_PATTERN, output, int)
    cap = _extract_match(CAP_PATTERN, output, int)
    content = _extract_match(QUOTED_STRING_PATTERN, output, str) or ""

    if ptr is None or len_ is None or cap is None:
        raise ValueError(f"Could not parse rstring output: {output[:200]}")

    return StringOutput(
        ptr=ptr, len=len_, cap=cap, content=content, raw=output,
    )


def rstr_output(output: str) -> StrOutput:
    """
    Parse rstr command output.

    Example input:
        s: &str ptr=0x100003f50 len=11
        "hello world"
    """
    ptr = _extract_match(PTR_PATTERN, output, int, base=16)
    len_ = _extract_match(LEN_PATTERN, output, int)
    content = _extract_match(QUOTED_STRING_PATTERN, output, str) or ""

    if ptr is None or len_ is None:
        raise ValueError(f"Could not parse rstr output: {output[:200]}")

    return StrOutput(ptr=ptr, len=len_, content=content, raw=output)


def memory_read(output: str) -> MemoryOutput:
    """
    Parse memory read command output.

    Example input:
        0x16fdfda18: 0x0000000000000005 0x000000010065ddc0
        0x16fdfda28: 0x0000000000000005
    """
    values: List[int] = []
    address: Optional[int] = None

    for line in output.strip().split('\n'):
        if match := MEMORY_ADDR_PATTERN.match(line):
            if address is None:
                address = int(match.group(1), 16)
            # Extract all hex values after address
            for hv in MEMORY_VALUE_PATTERN.findall(line[match.end():]):
                values.append(int(hv, 16))

    if address is None:
        raise ValueError(f"Could not parse memory read: {output[:200]}")

    return MemoryOutput(address=address, values=values, raw=output)


def rslice_output(output: str) -> SliceOutput:
    """
    Parse rslice command output.

    Example input:
        &[u32] ptr=0x100604060 len=3 (type_info)
        [2, 3, 4]
    """
    ptr = _extract_match(PTR_PATTERN, output, int, base=16)
    len_ = _extract_match(LEN_PATTERN, output, int)
    elem_type = _extract_match(SLICE_TYPE_PATTERN, output, str) or ""

    if ptr is None or len_ is None:
        raise ValueError(f"Could not parse rslice output: {output[:200]}")

    elements = _parse_element_list(output)

    return SliceOutput(
        ptr=ptr, len=len_, elem_type=elem_type, elements=elements, raw=output
    )


def rbox_output(output: str) -> BoxOutput:
    """
    Parse rbox command output.

    Example input (thin):
        Box<i32> ptr=0x100604060 (type_info)
        42

    Example input (fat):
        Box<str> ptr=0x100604060 len=12 (type_info)
        "boxed string"
    """
    ptr = _extract_match(PTR_PATTERN, output, int, base=16)
    inner_type = _extract_match(BOX_TYPE_PATTERN, output, str) or ""
    len_ = _extract_match(LEN_PATTERN, output, int)

    if ptr is None:
        raise ValueError(f"Could not parse rbox output: {output[:200]}")

    is_fat = len_ is not None

    # Parse value from second line
    lines = output.strip().split('\n')
    value = None
    if len(lines) >= 2:
        val_line = lines[-1].strip()
        # String content
        if val_line.startswith('"') and val_line.endswith('"'):
            value = val_line[1:-1]
        # Integer
        elif val_line.isdigit() or (val_line.startswith('-') and val_line[1:].isdigit()):
            value = int(val_line)
        else:
            value = val_line

    return BoxOutput(
        ptr=ptr, inner_type=inner_type, len=len_, is_fat=is_fat, value=value, raw=output
    )


def rstruct_output(output: str) -> StructOutput:
    """
    Parse rstruct command output.

    Example input:
        Person @ 0x16fdfdab0 (72 bytes) {
          name: String = String len=5 "Alice"
          age: u32 = 30
          location: Point {
            x: i32 = 10
            y: i32 = 20
          }
        }
    """
    # Parse header: TypeName @ 0xaddr (N bytes)
    header_match = STRUCT_HEADER_PATTERN.match(output)
    if not header_match:
        raise ValueError(f"Could not parse rstruct header: {output[:200]}")

    type_name = header_match.group(1)
    address = int(header_match.group(2), 16)
    size = int(header_match.group(3))

    # Parse fields (top level with = value or { for nested)
    fields = []
    for match in STRUCT_FIELD_PATTERN.finditer(output):
        value = match.group(3) if match.group(3) else "{...}"
        fields.append(StructField(
            name=match.group(1),
            type_name=match.group(2),
            value=value.strip()
        ))

    return StructOutput(
        type_name=type_name, address=address, size=size, fields=fields, raw=output
    )


# ============================================================================
# Parser Combinators
# ============================================================================

def field(name: str) -> Callable[[str], Any]:
    """
    Extract named field from output.

    Usage: Cmd("rvec v").map(field("len"))  # returns int
    """
    # Build patterns for this field name
    hex_pat = re.compile(rf'{name}=(0x[0-9a-fA-F]+)')
    int_pat = re.compile(rf'{name}=(\d+)')
    str_pat = re.compile(rf'{name}=(\S+)')

    def parser(output: str) -> Any:
        if match := hex_pat.search(output):
            return int(match.group(1), 16)
        if match := int_pat.search(output):
            return int(match.group(1))
        if match := str_pat.search(output):
            return match.group(1)
        raise ValueError(f"Field '{name}' not found")
    return parser


def contains(pattern: str) -> Callable[[str], bool]:
    """
    Check if output contains pattern.

    Usage: Check(contains("len=5")(output), "should have len=5")
    """
    def checker(output: str) -> bool:
        return pattern in output
    return checker


def matches(regex: str) -> Callable[[str], bool]:
    """
    Check if output matches regex.

    Usage: Check(matches(r"ptr=0x[0-9a-f]+")(output), "should have ptr")
    """
    compiled = re.compile(regex)
    def checker(output: str) -> bool:
        return bool(compiled.search(output))
    return checker


# ============================================================================
# Normalization for Equivalence Testing
# ============================================================================

def wrap(obj) -> dict:
    """
    Normalize parsed output to comparable dict for equivalence testing.

    This allows comparing our custom commands with raw LLDB equivalents:
        wrap(rvec_output(our_cmd)) == wrap(memory_read(lldb_cmd))

    All outputs normalize to a dict with consistent keys:
        - ptr: pointer address (int)
        - len: length (int)
        - cap: capacity (int, optional)
        - data: content/elements (varies)
        - type: type name (str, optional)

    Usage:
        vec = yield Cmd("rvec v").map(rvec_output)
        mem = yield Cmd("memory read ...").map(memory_read)
        assert wrap(vec)["ptr"] == wrap(mem)["ptr"]
    """
    if isinstance(obj, VecOutput):
        return {
            "ptr": obj.ptr,
            "len": obj.len,
            "cap": obj.cap,
            "data": obj.elements,
            "type": obj.elem_type,
        }
    elif isinstance(obj, StringOutput):
        return {
            "ptr": obj.ptr,
            "len": obj.len,
            "cap": obj.cap,
            "data": obj.content,
            "type": "String",
        }
    elif isinstance(obj, StrOutput):
        return {
            "ptr": obj.ptr,
            "len": obj.len,
            "data": obj.content,
            "type": "&str",
        }
    elif isinstance(obj, SliceOutput):
        return {
            "ptr": obj.ptr,
            "len": obj.len,
            "data": obj.elements,
            "type": obj.elem_type,
        }
    elif isinstance(obj, BoxOutput):
        result = {
            "ptr": obj.ptr,
            "type": obj.inner_type,
            "is_fat": obj.is_fat,
            "data": obj.value,
        }
        if obj.len is not None:
            result["len"] = obj.len
        return result
    elif isinstance(obj, StructOutput):
        return {
            "ptr": obj.address,
            "size": obj.size,
            "type": obj.type_name,
            "fields": {f.name: {"type": f.type_name, "value": f.value} for f in obj.fields},
        }
    elif isinstance(obj, MemoryOutput):
        # Memory output as-is, caller extracts relevant fields
        return {
            "address": obj.address,
            "values": obj.values,
        }
    elif isinstance(obj, dict):
        # Already a dict, pass through
        return obj
    else:
        raise TypeError(f"Cannot wrap {type(obj).__name__}")


def wrap_memory_as_vec(mem: MemoryOutput, elem_size: int = 8) -> dict:
    """
    Interpret raw memory as Vec<T> layout for comparison.

    Vec layout (64-bit): [len (8 bytes), ptr (8 bytes), cap (8 bytes)]
    or: [ptr (8 bytes), len (8 bytes), cap (8 bytes)] depending on version.

    Args:
        mem: Memory output from reading &vec address
        elem_size: Size of each element in bytes (default 8 for pointers)

    Returns normalized dict matching wrap(VecOutput) format.
    """
    if len(mem.values) < 3:
        raise ValueError(f"Need at least 3 values for Vec layout, got {len(mem.values)}")

    # Try both possible layouts
    # Layout 1: [len, ptr, cap] - older rustc
    # Layout 2: [ptr, len, cap] - newer rustc (more common)
    v0, v1, v2 = mem.values[0], mem.values[1], mem.values[2]

    # Heuristic: ptr should be a heap address (usually > 0x100000000 on 64-bit)
    # len and cap should be small reasonable numbers
    if v1 > 0x100000000 and v0 < 0x10000 and v2 < 0x10000:
        # Layout 1: [len, ptr, cap]
        return {"len": v0, "ptr": v1, "cap": v2}
    else:
        # Layout 2: [ptr, len, cap] (default)
        return {"ptr": v0, "len": v1, "cap": v2}


def wrap_memory_as_string(mem: MemoryOutput) -> dict:
    """
    Interpret raw memory as String layout for comparison.

    String has same layout as Vec<u8>: [ptr, len, cap]
    """
    return wrap_memory_as_vec(mem)


def wrap_memory_as_slice(mem: MemoryOutput) -> dict:
    """
    Interpret raw memory as &[T] fat pointer layout for comparison.

    Slice layout (64-bit): [ptr (8 bytes), len (8 bytes)]
    """
    if len(mem.values) < 2:
        raise ValueError(f"Need at least 2 values for slice layout, got {len(mem.values)}")

    return {"ptr": mem.values[0], "len": mem.values[1]}


def wrap_memory_as_str(mem: MemoryOutput) -> dict:
    """
    Interpret raw memory as &str fat pointer layout for comparison.

    Same as slice: [ptr (8 bytes), len (8 bytes)]
    """
    return wrap_memory_as_slice(mem)


# ============================================================================
# Internal Helpers
# ============================================================================

def _extract_match(
    pattern: re.Pattern,
    text: str,
    converter: type,
    base: int = 10
) -> Optional[Any]:
    """Extract and convert first capture group from pattern match."""
    if match := pattern.search(text):
        value = match.group(1)
        if converter is int:
            return int(value, base)
        return converter(value)
    return None


def _parse_element_list(output: str) -> List[Any]:
    """Parse [1, 2, 3, ...] element list from output."""
    elements = []
    if match := ELEMENT_LIST_PATTERN.search(output):
        for part in match.group(1).split(','):
            part = part.strip()
            if part:
                try:
                    elements.append(int(part))
                except ValueError:
                    elements.append(part)
    return elements
