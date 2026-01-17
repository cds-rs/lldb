# lldb_rust/core/readers.py
"""Core reader functions for Rust type extraction.

Uses the Q query system for fluent navigation with automatic fallbacks.
Falls back to raw memory parsing when type info is unavailable.
"""

import re
from typing import Optional, Tuple

from ..ports import DebugContext
from ..query import Q
from .states import VecState, StringState, StrState, SliceState, BoxState, StructState, FieldInfo


# ============================================================================
# Type Size Lookup
# ============================================================================

TYPE_SIZES = {
    # Rust types
    'u8': 1, 'i8': 1, 'bool': 1,
    'u16': 2, 'i16': 2,
    'u32': 4, 'i32': 4, 'f32': 4,
    'u64': 8, 'i64': 8, 'f64': 8, 'usize': 8, 'isize': 8,
    # C type names (LLDB representations)
    'unsigned char': 1, 'signed char': 1, 'char': 1,
    'unsigned short': 2, 'short': 2,
    'unsigned int': 4, 'int': 4, 'float': 4,
    'unsigned long': 8, 'long': 8, 'double': 8,
    'unsigned long long': 8, 'long long': 8,
}


def parse_vec_element_type(type_name: str) -> Tuple[str, int]:
    """Parse element type from Vec<T> type name."""
    match = re.search(r'Vec<([^,>]+)', type_name)
    if not match:
        return ("?", 1)
    elem = match.group(1).strip()
    return (elem, TYPE_SIZES.get(elem, 8))


def parse_slice_element_type(type_name: str) -> Tuple[str, int]:
    """Parse element type from &[T] type name."""
    match = re.search(r'&(?:mut )?\[([^\]]+)\]', type_name)
    if not match:
        return ("?", 1)
    elem = match.group(1).strip()
    return (elem, TYPE_SIZES.get(elem, 8))


# ============================================================================
# Raw Memory Fallback
# ============================================================================

def extract_vec_raw(ctx: DebugContext, addr: int) -> Optional[Tuple[int, int, int, str]]:
    """Extract (ptr, len, cap, layout) from raw memory when type info fails."""
    layouts = [
        ("ptr_len_cap", (0, 8, 16)),
        ("len_ptr_cap", (8, 0, 16)),
        ("ptr_cap_len", (0, 16, 8)),
    ]
    for name, (ptr_off, len_off, cap_off) in layouts:
        try:
            ptr = ctx.read_ptr(addr + ptr_off)
            ln = ctx.read_u64(addr + len_off)
            cap = ctx.read_u64(addr + cap_off)

            if ctx.looks_like_ptr(ptr) and ln <= cap and cap < 0x1_0000_0000:
                return (ptr, ln, cap, name)
        except Exception:
            pass
    return None


# ============================================================================
# Vec Reader
# ============================================================================

def read_vec(ctx: DebugContext, sym: str, max_bytes: int = 512) -> Optional[VecState]:
    """
    Read Vec<T> using Q query system with raw memory fallback.

    Q provides fluent navigation through Vec's nested structure:
        Vec -> buf -> inner -> ptr -> pointer -> pointer
    with automatic fallbacks for different Rust versions.
    """
    val = ctx.eval(sym)
    q = Q.from_value(val)

    # Get type info for element parsing
    type_name = val.type_name()
    elem_type, elem_size = parse_vec_element_type(type_name)

    # Try Q-based extraction first
    fields_result = q.vec_fields()
    source = "type_info"

    if fields_result.is_ok():
        ptr, ln, cap = fields_result.value
    else:
        # Fall back to raw memory
        addr = val.address() or ctx.address_of(sym)
        result = extract_vec_raw(ctx, addr)
        if result is None:
            return None
        ptr, ln, cap, source = result

    # Read data
    read_size = min(ln * elem_size, max_bytes)
    data = ctx.read_bytes(ptr, read_size) if read_size > 0 else b""

    return VecState(
        ptr=ptr, len=ln, cap=cap, data=data, source=source,
        elem_type=elem_type, elem_size=elem_size
    )


# ============================================================================
# String Reader
# ============================================================================

def read_string(ctx: DebugContext, sym: str, max_bytes: int = 1024) -> Optional[StringState]:
    """
    Read String using Q query system with raw memory fallback.

    String wraps Vec<u8>, so Q navigates through .vec to get fields.
    """
    val = ctx.eval(sym)
    q = Q.from_value(val)

    # Try Q-based extraction (String -> vec -> Vec fields)
    fields_result = q.string_fields()
    source = "type_info"

    if fields_result.is_ok():
        ptr, ln, cap = fields_result.value
    else:
        # Fall back to raw memory
        addr = val.address() or ctx.address_of(sym)
        result = extract_vec_raw(ctx, addr)
        if result is None:
            return None
        ptr, ln, cap, source = result

    # Read string data
    read_size = min(ln, max_bytes)
    data = ctx.read_bytes(ptr, read_size) if read_size > 0 else b""

    return StringState(ptr=ptr, len=ln, cap=cap, data=data, source=source)


# ============================================================================
# &str Reader
# ============================================================================

def read_str(ctx: DebugContext, sym: str, max_bytes: int = 1024) -> Optional[StrState]:
    """
    Read &str using Q query system with raw memory fallback.

    &str is a fat pointer: (data_ptr, length) - 16 bytes total.
    """
    val = ctx.eval(sym)
    q = Q.from_value(val)

    # Try Q-based extraction
    fields_result = q.slice_fields()
    source = "type_info"

    if fields_result.is_ok():
        ptr, ln = fields_result.value
    else:
        # Fall back to raw memory (ptr at offset 0, len at offset 8)
        addr = val.address() or ctx.address_of(sym)
        ptr = ctx.read_ptr(addr)
        ln = ctx.read_u64(addr + 8)
        if not ctx.looks_like_ptr(ptr):
            return None
        source = "raw"

    # Read string data
    read_size = min(ln, max_bytes)
    data = ctx.read_bytes(ptr, read_size) if read_size > 0 else b""

    return StrState(ptr=ptr, len=ln, data=data, source=source)


# ============================================================================
# Slice Reader
# ============================================================================

def read_slice(ctx: DebugContext, sym: str, max_bytes: int = 512) -> Optional[SliceState]:
    """
    Read &[T] using Q query system with raw memory fallback.

    Slice is a fat pointer like &str: (data_ptr, length) - 16 bytes.
    """
    val = ctx.eval(sym)
    q = Q.from_value(val)

    # Get type info for element parsing
    type_name = val.type_name()
    elem_type, elem_size = parse_slice_element_type(type_name)

    # Try Q-based extraction
    fields_result = q.slice_fields()
    source = "type_info"

    if fields_result.is_ok():
        ptr, ln = fields_result.value
    else:
        # Fall back to raw memory
        addr = val.address() or ctx.address_of(sym)
        ptr = ctx.read_ptr(addr)
        ln = ctx.read_u64(addr + 8)
        if not ctx.looks_like_ptr(ptr):
            return None
        source = "raw"

    # Read data
    read_size = min(ln * elem_size, max_bytes)
    data = ctx.read_bytes(ptr, read_size) if read_size > 0 else b""

    return SliceState(
        ptr=ptr, len=ln, data=data, source=source,
        elem_type=elem_type, elem_size=elem_size
    )


# ============================================================================
# Box Reader
# ============================================================================

def _is_fat_box(type_name: str) -> bool:
    """Check if Box type is a fat pointer (unsized inner type)."""
    return (
        "Box<str" in type_name or
        ("Box<[" in type_name and "]>" in type_name) or
        "Box<dyn " in type_name
    )


def read_box(ctx: DebugContext, sym: str, max_bytes: int = 512) -> Optional[BoxState]:
    """
    Read Box<T> using Q query system.

    Box has two representations in LLDB:
    - Thin pointer (sized T): LLDB shows as T*, pointer value is the data
    - Fat pointer (unsized T): Has data_ptr + length fields
    """
    val = ctx.eval(sym)
    q = Q.from_value(val)
    type_name = val.type_name()

    # Parse inner type from Box<T>
    match = re.search(r'Box<([^,>]+)', type_name)
    inner_type = match.group(1).strip() if match else "?"

    is_fat = _is_fat_box(type_name)

    if is_fat:
        # Fat pointer: use slice_fields to get (ptr, len)
        fields_result = q.slice_fields()
        if fields_result.is_ok():
            ptr, ln = fields_result.value
        else:
            # Fallback to raw memory
            addr = val.address() or ctx.address_of(sym)
            ptr = ctx.read_ptr(addr)
            ln = ctx.read_u64(addr + 8)
            if not ctx.looks_like_ptr(ptr):
                return None
        source = "fat_ptr"
    else:
        # Thin pointer: Q wraps what LLDB sees as T*
        if q.is_pointer():
            ptr = q.unsigned().unwrap_or(0)
            ln = q.deref().byte_size() if q.deref().is_valid() else 8
        else:
            # Try unwrap_box navigation
            ptr_q = q.unwrap_box()
            ptr = ptr_q.unsigned().unwrap_or(0)
            ln = val.byte_size() if val.byte_size() != 8 else 8

        if not ctx.looks_like_ptr(ptr):
            return None
        source = "thin_ptr"

    # Read data
    read_size = min(ln, max_bytes)
    data = ctx.read_bytes(ptr, read_size) if read_size > 0 else b""

    return BoxState(
        ptr=ptr, len=ln, data=data, source=source,
        inner_type=inner_type, is_fat=is_fat
    )


# ============================================================================
# Struct Reader
# ============================================================================

# Primitive types that we read as values (not recursed into)
PRIMITIVE_TYPES = {
    'bool', 'char',
    'i8', 'i16', 'i32', 'i64', 'i128', 'isize',
    'u8', 'u16', 'u32', 'u64', 'u128', 'usize',
    'f32', 'f64',
    # C type names from LLDB
    'int', 'unsigned int', 'long', 'unsigned long',
    'short', 'unsigned short', 'char', 'unsigned char',
    'float', 'double', 'long long', 'unsigned long long',
}


def _is_primitive(type_name: str) -> bool:
    """Check if type is a primitive that should be read as a value."""
    # Strip pointer markers and whitespace
    clean = type_name.strip().rstrip('*').strip()
    return clean in PRIMITIVE_TYPES


def _is_known_type(type_name: str) -> Optional[str]:
    """Check if type is a known Rust type we have a reader for."""
    if "Vec<" in type_name:
        return "vec"
    if "String" in type_name and "Box" not in type_name:
        return "string"
    if "Box<" in type_name:
        return "box"
    if type_name.startswith("&[") or "&mut [" in type_name:
        return "slice"
    if type_name == "&str" or type_name.startswith("&str"):
        return "str"
    return None


def read_field_value(ctx: DebugContext, q: Q, sym_path: str):
    """
    Read a field's value, dispatching to appropriate reader based on type.

    Returns: primitive value, state object, pointer address, or nested StructState
    """
    type_name = q.type_name() or ""

    # Check for known Rust types first
    known = _is_known_type(type_name)
    if known == "vec":
        return read_vec(ctx, sym_path)
    elif known == "string":
        return read_string(ctx, sym_path)
    elif known == "box":
        return read_box(ctx, sym_path)
    elif known == "slice":
        return read_slice(ctx, sym_path)
    elif known == "str":
        return read_str(ctx, sym_path)

    # Pointers - just return address
    if q.is_pointer():
        return ("ptr", q.unsigned().unwrap_or(0))

    # Primitives - read value directly
    if _is_primitive(type_name):
        # Try signed for signed types, unsigned otherwise
        if type_name.startswith('i') or type_name in ('int', 'long', 'short', 'char'):
            return q.signed().unwrap_or(0)
        return q.unsigned().unwrap_or(0)

    # Check for enum (has variants) - simplified handling
    # Enums in LLDB often show as the variant directly
    if q.num_children() == 0:
        # Leaf value (unit struct or enum variant)
        return q.unsigned().unwrap_or(0)

    # Recurse into struct
    return read_struct_q(ctx, q, sym_path)


def read_struct_q(ctx: DebugContext, q: Q, sym_path: str) -> Optional[StructState]:
    """
    Read a struct from a Q query object.

    Rust's ownership model guarantees no circular references in owned data,
    so we can traverse without cycle detection.
    """
    if q.is_err():
        return None

    type_name = q.type_name() or "?"
    address = q.address().unwrap_or(0)
    size = q.byte_size()

    fields = []
    for child_q in q.children():
        field_name = child_q.name() or f"_{len(fields)}"
        field_type = child_q.type_name() or "?"
        field_size = child_q.byte_size()

        # Build path for recursive reads
        child_path = f"{sym_path}.{field_name}"

        # Read field value
        value = read_field_value(ctx, child_q, child_path)

        fields.append(FieldInfo(
            name=field_name,
            type_name=field_type,
            value=value,
            size=field_size,
        ))

    return StructState(
        type_name=type_name,
        address=address,
        size=size,
        fields=fields,
        source="type_info",
    )


def read_struct(ctx: DebugContext, sym: str) -> Optional[StructState]:
    """
    Read a Rust struct using Q query system.

    Recursively reads all fields, dispatching to appropriate readers
    for known types (Vec, String, Box, etc.) and recursing for nested structs.

    Rust's borrow checker guarantees no circular ownership, so we can
    traverse the type graph without cycle detection.
    """
    val = ctx.eval(sym)
    q = Q.from_value(val)
    return read_struct_q(ctx, q, sym)
