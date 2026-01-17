# lldb_rust/types.py
# Rust type detection utilities

import re


# Map Rust/LLDB type names to (size_in_bytes, format_for_display, is_signed)
ELEMENT_TYPE_INFO = {
    # Unsigned integers
    'u8': (1, 'x', False),
    'u16': (2, 'x', False),
    'u32': (4, 'x', False),
    'u64': (8, 'x', False),
    'u128': (16, 'x', False),
    'usize': (8, 'x', False),  # Assuming 64-bit
    # Signed integers
    'i8': (1, 'd', True),
    'i16': (2, 'd', True),
    'i32': (4, 'd', True),
    'i64': (8, 'd', True),
    'i128': (16, 'd', True),
    'isize': (8, 'd', True),  # Assuming 64-bit
    # Floats
    'f32': (4, 'f', True),
    'f64': (8, 'f', True),
    # LLDB representations
    'unsigned char': (1, 'x', False),
    'unsigned short': (2, 'x', False),
    'unsigned int': (4, 'x', False),
    'unsigned long': (8, 'x', False),
    'signed char': (1, 'd', True),
    'short': (2, 'd', True),
    'int': (4, 'd', True),
    'long': (8, 'd', True),
    'float': (4, 'f', True),
    'double': (8, 'f', True),
}


def get_element_info(type_name):
    """
    Parse Vec<T> or &[T] type name and return element info.
    Returns: (element_type, element_size, display_format) or None if unknown.

    element_type: string like 'u32', 'i64', etc.
    element_size: size in bytes (1, 2, 4, 8, 16)
    display_format: 'x' for hex, 'd' for decimal, 'f' for float
    """
    if not type_name:
        return None

    # Extract element type from Vec<T>, &[T], Box<[T]>, etc.
    # LLDB may show C-style types like "unsigned int" instead of "u32"
    # Use a general pattern to extract the first type parameter
    patterns = [
        r'Vec<([^,>]+)',        # Vec<T> or Vec<T, Alloc> - capture until , or >
        r'&\[([^\]]+)\]',       # &[T]
        r'&mut \[([^\]]+)\]',   # &mut [T]
        r'Box<\[([^\]]+)\]',    # Box<[T]>
    ]

    element_type = None
    for pattern in patterns:
        match = re.search(pattern, type_name)
        if match:
            element_type = match.group(1).strip()
            break

    if not element_type:
        return None

    # Check direct match first
    info = ELEMENT_TYPE_INFO.get(element_type)
    if info:
        return (element_type, info[0], info[1])

    # Try normalizing: remove array size suffix like "[T; N]" -> "T"
    if ';' in element_type:
        element_type = element_type.split(';')[0].strip()
        info = ELEMENT_TYPE_INFO.get(element_type)
        if info:
            return (element_type, info[0], info[1])

    return None


def is_rust_str(val):
    """Check if value looks like a Rust &str (has data_ptr + length/len)."""
    if not val or not val.IsValid():
        return False
    names = {val.GetChildAtIndex(i).GetName() for i in range(val.GetNumChildren())}
    return "data_ptr" in names and ("length" in names or "len" in names)


def is_rust_string(val):
    """Check if value looks like a Rust String (has ptr + len + cap)."""
    if not val or not val.IsValid():
        return False
    names = {val.GetChildAtIndex(i).GetName() for i in range(val.GetNumChildren())}
    return {"ptr", "len", "cap"}.issubset(names)


def get_rust_type_kind(val):
    """
    Detect Rust type kind from LLDB type info.
    Returns: 'str_ref', 'string', 'box_str', 'slice_u8', 'vec_u8', 'box_slice_u8', 'unknown'
    """
    if not val or not val.IsValid():
        return "unknown"

    type_name = val.GetTypeName() or ""

    # Normalize: remove "alloc::" prefixes, whitespace
    normalized = type_name.replace("alloc::string::", "").replace("alloc::vec::", "")
    normalized = normalized.replace("alloc::boxed::", "").replace("core::str::", "")

    # String (owned, growable)
    if "String" in normalized and "Box" not in normalized:
        return "string"

    # Vec<u8> - LLDB shows "unsigned char" for u8
    if "Vec<u8" in normalized or "Vec<unsigned char" in type_name:
        return "vec_u8"

    # Box<str>
    if "Box<str" in normalized:
        return "box_str"

    # Box<[u8]>
    if "Box<[u8]" in normalized or "Box<[unsigned char]" in type_name:
        return "box_slice_u8"

    # &[u8] - byte slice (check BEFORE str_ref since both have data_ptr + length)
    # Type name contains "&[u8]" or "&[unsigned char]"
    if "&[u8]" in type_name or "&[unsigned char]" in type_name:
        return "slice_u8"

    # &str - check for fat pointer structure with data_ptr + length
    # Only match if it's actually &str, not &[u8]
    if is_rust_str(val) and ("&str" in type_name or type_name == "&str"):
        return "str_ref"

    # Fallback: if it has data_ptr + length structure but unknown type
    if is_rust_str(val):
        # Could be &str or &[u8] - check type name more carefully
        if "[" in type_name:
            return "slice_u8"
        return "str_ref"

    return "unknown"


# ============================================================================
# Type field extraction helpers
# ============================================================================

# All possible 3-word layout orderings for Vec/String (ptr, len, cap)
ALL_LAYOUTS = (
    "ptr_len_cap",
    "len_ptr_cap",
    "ptr_cap_len",
    "len_cap_ptr",
    "cap_ptr_len",
    "cap_len_ptr",
)


def get_child_unsigned(val, *names):
    """Get unsigned value from child member, trying multiple possible names."""
    for name in names:
        child = val.GetChildMemberWithName(name)
        if child and child.IsValid():
            return child.GetValueAsUnsigned()
    return None


def get_vec_fields_from_type(val):
    """
    Try to extract Vec fields (ptr, len, cap) using LLDB's type info.
    Returns (ptr, len, cap) or None if not available.

    Vec structure (as of recent Rust):
      Vec<T> {
        buf: RawVec<T> {
          inner: RawVecInner {
            ptr: Unique<T> {
              pointer: NonNull<T> {
                pointer: *const T   <-- actual pointer
              }
              _marker
            }
            cap: Cap(__0: usize)
            alloc: A
          }
          _marker
        }
        len: usize
      }
    """
    ptr = None
    ln = None
    cap = None

    # Get len directly from Vec
    ln = get_child_unsigned(val, "len", "length")

    # Navigate: buf -> inner -> ptr -> pointer -> pointer (for NonNull)
    buf = val.GetChildMemberWithName("buf")
    if buf and buf.IsValid():
        # Try buf.inner first (newer layout)
        inner = buf.GetChildMemberWithName("inner")
        if inner and inner.IsValid():
            # inner.ptr is Unique<T>
            unique = inner.GetChildMemberWithName("ptr")
            if unique and unique.IsValid():
                # Unique.pointer is NonNull<T>
                nonnull = unique.GetChildMemberWithName("pointer")
                if nonnull and nonnull.IsValid():
                    # NonNull.pointer is *const T
                    raw_ptr = nonnull.GetChildMemberWithName("pointer")
                    if raw_ptr and raw_ptr.IsValid():
                        ptr = raw_ptr.GetValueAsUnsigned()
                    else:
                        # Maybe NonNull is transparent, try direct value
                        ptr = nonnull.GetValueAsUnsigned()
                else:
                    ptr = unique.GetValueAsUnsigned()
            # inner.cap.__0 (Cap is a newtype wrapper)
            cap_wrapper = inner.GetChildMemberWithName("cap")
            if cap_wrapper and cap_wrapper.IsValid():
                cap_inner = cap_wrapper.GetChildMemberWithName("__0")
                if cap_inner and cap_inner.IsValid():
                    cap = cap_inner.GetValueAsUnsigned()
                else:
                    cap = cap_wrapper.GetValueAsUnsigned()
        else:
            # Older layout: buf.ptr.pointer directly
            ptr_wrapper = buf.GetChildMemberWithName("ptr")
            if ptr_wrapper and ptr_wrapper.IsValid():
                pointer = ptr_wrapper.GetChildMemberWithName("pointer")
                if pointer and pointer.IsValid():
                    # Check for NonNull wrapper
                    inner_ptr = pointer.GetChildMemberWithName("pointer")
                    if inner_ptr and inner_ptr.IsValid():
                        ptr = inner_ptr.GetValueAsUnsigned()
                    else:
                        ptr = pointer.GetValueAsUnsigned()
                else:
                    ptr = ptr_wrapper.GetValueAsUnsigned()
            cap = get_child_unsigned(buf, "cap", "capacity")

    if ptr is not None and ln is not None and cap is not None:
        return (ptr, ln, cap)
    return None


def get_string_fields_from_type(val):
    """
    Try to extract String fields (ptr, len, cap) using LLDB's type info.
    String wraps Vec<u8>, so we look for vec child.
    Returns (ptr, len, cap) or None if not available.
    """
    # String has a vec: Vec<u8> field
    vec = val.GetChildMemberWithName("vec")
    if vec and vec.IsValid():
        return get_vec_fields_from_type(vec)

    # Fall back to trying direct children
    return get_vec_fields_from_type(val)


def get_slice_fields_from_type(val):
    """
    Try to extract slice fields (ptr, len) using LLDB's type info.
    Returns (ptr, len) or None if not available.
    """
    ptr = get_child_unsigned(val, "data_ptr", "pointer", "ptr")
    ln = get_child_unsigned(val, "length", "len")

    if ptr is not None and ln is not None:
        return (ptr, ln)
    return None


def try_3word_layout(process, hdr_addr, layout, read_u64_func, looks_like_ptr_func):
    """Try to interpret 3 u64s as (ptr, len, cap) with given layout.

    This is a unified fallback for both Vec and String raw memory parsing.

    Args:
        process: LLDB process for memory reads
        hdr_addr: Address of the 3-word header
        layout: One of ALL_LAYOUTS
        read_u64_func: Function to read a u64 from process memory
        looks_like_ptr_func: Function to validate pointer values

    Returns:
        (ptr, len, cap) tuple or None if layout doesn't match
    """
    w0 = read_u64_func(process, hdr_addr + 0)
    w1 = read_u64_func(process, hdr_addr + 8)
    w2 = read_u64_func(process, hdr_addr + 16)

    if layout == "ptr_len_cap":
        ptr, ln, cap = w0, w1, w2
    elif layout == "len_ptr_cap":
        ln, ptr, cap = w0, w1, w2
    elif layout == "ptr_cap_len":
        ptr, cap, ln = w0, w1, w2
    elif layout == "len_cap_ptr":
        ln, cap, ptr = w0, w1, w2
    elif layout == "cap_ptr_len":
        cap, ptr, ln = w0, w1, w2
    elif layout == "cap_len_ptr":
        cap, ln, ptr = w0, w1, w2
    else:
        return None

    if not looks_like_ptr_func(ptr) or ln > cap:
        return None

    return (ptr, ln, cap)
