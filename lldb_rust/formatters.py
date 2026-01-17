# lldb_rust/formatters.py
"""Output formatters for Rust type states.

Pure formatting functions - no LLDB dependency.
"""

import struct
from typing import Optional

from .core import VecState, StringState, StrState, SliceState, BoxState, StructState, FieldInfo


# ============================================================================
# Dump Modes
# ============================================================================

# Dump mode: None=summary, or unit size (1, 2, 4, 8)
DUMP_SUMMARY = None
DUMP_BYTE = 1    # -b
DUMP_HALF = 2    # -h
DUMP_WORD = 4    # -w
DUMP_GIANT = 8   # -g


# ============================================================================
# Helpers
# ============================================================================

def _unpack_element(raw: bytes, elem_size: int) -> int:
    """Unpack a single element from raw bytes."""
    unpack_fmts = {1: 'B', 2: '<H', 4: '<I', 8: '<Q'}
    fmt = unpack_fmts.get(elem_size)
    if fmt and len(raw) >= elem_size:
        return struct.unpack(fmt, raw[:elem_size])[0] if elem_size > 1 else raw[0]
    return 0


def _format_elements_preview(data: bytes, elem_size: int, length: int, max_elems: int = 16) -> str:
    """Format raw data as element list preview."""
    if not data or elem_size == 0:
        return "[]"

    count = min(len(data) // elem_size, max_elems, length)
    elements = [
        str(_unpack_element(data[i * elem_size:(i + 1) * elem_size], elem_size))
        for i in range(count)
    ]

    suffix = ", ..." if length > max_elems else ""
    return "[%s%s]" % (", ".join(elements), suffix)


def _format_hex_unit(unit_bytes: bytes, unit_size: int) -> str:
    """Format bytes as a hex unit of given size."""
    if len(unit_bytes) < unit_size:
        return ' '.join('%02x' % b for b in unit_bytes)

    formats = {
        1: ('%02x', 'B'),
        2: ('%04x', '<H'),
        4: ('%08x', '<I'),
        8: ('%016x', '<Q'),
    }
    fmt, unpack = formats.get(unit_size, ('%02x', 'B'))
    val = struct.unpack(unpack, unit_bytes[:unit_size])[0] if unit_size > 1 else unit_bytes[0]
    return fmt % val


# ============================================================================
# Hexdump
# ============================================================================

def format_hexdump(data: bytes, base_addr: int, unit_size: int = 1) -> str:
    """Format data as hexdump with ASCII column."""
    lines = []
    bytes_per_line = 16

    for i in range(0, len(data), bytes_per_line):
        chunk = data[i:i+bytes_per_line]
        hex_parts = [
            _format_hex_unit(chunk[j:j+unit_size], unit_size)
            for j in range(0, len(chunk), unit_size)
        ]
        ascii_part = ''.join(chr(b) if 32 <= b < 127 else '.' for b in chunk)
        lines.append("0x%08x  %-48s  %s" % (base_addr + i, ' '.join(hex_parts), ascii_part))

    return '\n'.join(lines)


# ============================================================================
# Vec Formatters
# ============================================================================

def format_vec_summary(state: VecState) -> str:
    """Format Vec as summary line."""
    return "Vec<%s> ptr=0x%x len=%d cap=%d" % (
        state.elem_type, state.ptr, state.len, state.cap
    )


def format_vec_preview(state: VecState, max_elems: int = 16) -> str:
    """Format Vec elements as list preview."""
    return _format_elements_preview(state.data, state.elem_size, state.len, max_elems)


def format_vec_output(state: VecState, dump_mode=DUMP_SUMMARY) -> str:
    """Format Vec output based on dump mode."""
    header = "Vec<%s> ptr=0x%x len=%d cap=%d (%s)" % (
        state.elem_type, state.ptr, state.len, state.cap, state.source
    )
    if dump_mode is not None:
        return header + "\n" + format_hexdump(state.data, state.ptr, dump_mode)
    else:
        return header + "\n" + format_vec_preview(state)


# ============================================================================
# String Formatters
# ============================================================================

def format_string_preview(state: StringState, max_len: int = 80) -> str:
    """Format String content preview."""
    if not state.data:
        return '""'
    text = state.data.decode('utf-8', errors='replace')
    if len(text) > max_len:
        return '"%s..."' % text[:max_len]
    return '"%s"' % text


def format_string_output(state: StringState, dump_mode=DUMP_SUMMARY) -> str:
    """Format String output based on dump mode."""
    header = "String ptr=0x%x len=%d cap=%d (%s)" % (
        state.ptr, state.len, state.cap, state.source
    )
    if dump_mode is not None:
        return header + "\n" + format_hexdump(state.data, state.ptr, dump_mode)
    else:
        return header + "\n" + format_string_preview(state)


# ============================================================================
# &str Formatters
# ============================================================================

def format_str_preview(state: StrState, max_len: int = 80) -> str:
    """Format &str content preview."""
    if not state.data:
        return '""'
    text = state.data.decode('utf-8', errors='replace')
    if len(text) > max_len:
        return '"%s..."' % text[:max_len]
    return '"%s"' % text


def format_str_output(state: StrState, dump_mode=DUMP_SUMMARY) -> str:
    """Format &str output based on dump mode."""
    header = "&str ptr=0x%x len=%d (%s)" % (state.ptr, state.len, state.source)
    if dump_mode is not None:
        return header + "\n" + format_hexdump(state.data, state.ptr, dump_mode)
    else:
        return header + "\n" + format_str_preview(state)


# ============================================================================
# Slice Formatters
# ============================================================================

def format_slice_preview(state: SliceState, max_elems: int = 16) -> str:
    """Format slice elements as list preview."""
    return _format_elements_preview(state.data, state.elem_size, state.len, max_elems)


def format_slice_output(state: SliceState, dump_mode=DUMP_SUMMARY) -> str:
    """Format slice output based on dump mode."""
    header = "&[%s] ptr=0x%x len=%d (%s)" % (
        state.elem_type, state.ptr, state.len, state.source
    )
    if dump_mode is not None:
        return header + "\n" + format_hexdump(state.data, state.ptr, dump_mode)
    else:
        return header + "\n" + format_slice_preview(state)


# ============================================================================
# Box Formatters
# ============================================================================

def format_box_preview(state: BoxState, max_len: int = 80) -> str:
    """Format Box content preview."""
    if state.inner_type == "str":
        if not state.data:
            return '""'
        text = state.data.decode('utf-8', errors='replace')
        if len(text) > max_len:
            return '"%s..."' % text[:max_len]
        return '"%s"' % text
    elif state.is_fat:
        # Box<[T]> - show length
        return "(%d bytes)" % state.len
    else:
        # Thin box - show value if small
        if len(state.data) == 1:
            return str(state.data[0])
        elif len(state.data) == 2:
            return str(struct.unpack('<H', state.data)[0])
        elif len(state.data) == 4:
            return str(struct.unpack('<I', state.data)[0])
        elif len(state.data) == 8:
            return str(struct.unpack('<Q', state.data)[0])
        return "(%d bytes)" % len(state.data)


def format_box_output(state: BoxState, dump_mode=DUMP_SUMMARY) -> str:
    """Format Box output based on dump mode."""
    if state.is_fat:
        header = "Box<%s> ptr=0x%x len=%d (%s)" % (
            state.inner_type, state.ptr, state.len, state.source
        )
    else:
        header = "Box<%s> ptr=0x%x (%s)" % (
            state.inner_type, state.ptr, state.source
        )
    if dump_mode is not None:
        return header + "\n" + format_hexdump(state.data, state.ptr, dump_mode)
    else:
        return header + "\n" + format_box_preview(state)


# ============================================================================
# Struct Formatters
# ============================================================================

def _format_field_value(value, indent: int = 0) -> str:
    """Format a field value with appropriate indentation."""
    prefix = "  " * indent

    if value is None:
        return "None"

    # Pointer tuple
    if isinstance(value, tuple) and len(value) == 2 and value[0] == "ptr":
        return "0x%x" % value[1]

    # Primitive
    if isinstance(value, (int, float)):
        return str(value)

    # Known state types - format inline summary
    if isinstance(value, VecState):
        return "Vec len=%d cap=%d %s" % (
            value.len, value.cap,
            _format_elements_preview(value.data, value.elem_size, value.len, max_elems=5)
        )
    if isinstance(value, StringState):
        text = value.data.decode('utf-8', errors='replace')[:40]
        return 'String len=%d "%s%s"' % (value.len, text, "..." if value.len > 40 else "")
    if isinstance(value, StrState):
        text = value.data.decode('utf-8', errors='replace')[:40]
        return '&str len=%d "%s%s"' % (value.len, text, "..." if value.len > 40 else "")
    if isinstance(value, BoxState):
        return "Box<%s> ptr=0x%x" % (value.inner_type, value.ptr)
    if isinstance(value, SliceState):
        return "&[%s] len=%d" % (value.elem_type, value.len)

    # Nested struct - format recursively
    if isinstance(value, StructState):
        return _format_struct_fields(value, indent)

    return str(value)


def _format_struct_fields(state: StructState, indent: int = 0) -> str:
    """Format struct fields as tree."""
    lines = []
    prefix = "  " * indent

    for field in state.fields:
        value_str = _format_field_value(field.value, indent + 1)

        # For nested structs, put on next line
        if isinstance(field.value, StructState) and field.value.fields:
            lines.append("%s%s: %s {" % (prefix, field.name, _short_type(field.type_name)))
            lines.append(value_str)
            lines.append("%s}" % prefix)
        else:
            lines.append("%s%s: %s = %s" % (prefix, field.name, _short_type(field.type_name), value_str))

    return "\n".join(lines)


def _short_type(type_name: str) -> str:
    """Shorten type name for display."""
    # Remove common prefixes
    short = type_name
    for prefix in ["alloc::vec::", "alloc::string::", "alloc::boxed::", "core::option::"]:
        short = short.replace(prefix, "")
    # Truncate if still too long
    if len(short) > 40:
        short = short[:37] + "..."
    return short


def format_struct_output(state: StructState) -> str:
    """Format struct output as tree view."""
    header = "%s @ 0x%x (%d bytes)" % (
        _short_type(state.type_name), state.address, state.size
    )

    if not state.fields:
        return header + " {}"

    return header + " {\n" + _format_struct_fields(state, indent=1) + "\n}"
