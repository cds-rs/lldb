# lldb_rust/core/box_reader.py
"""Box reader using the query system.

Demonstrates how the monadic query API simplifies type navigation.
"""

from typing import Optional, Tuple
from dataclasses import dataclass

from ..query import Q, QResult
from ..ports import DebugContext
from .states import BoxState


# ============================================================================
# Box Layout Paths
# ============================================================================

# Rust Box<T> internal structure varies by version
# These are common paths to the inner pointer
BOX_PTR_PATHS = [
    ".0.pointer.pointer",      # Box with NonNull<T>
    ".0.pointer",              # Simpler layout
    ".pointer.pointer",
    ".pointer",
]

# For fat pointers (Box<str>, Box<[T]>), the length is at offset +8
FAT_PTR_LEN_PATHS = [
    ".1",                      # Second field of fat pointer tuple
    ".length",
]


# ============================================================================
# Inner Type Detection
# ============================================================================

@dataclass
class BoxInnerType:
    """Describes what's inside a Box."""
    name: str           # e.g., "i32", "str", "[u8]", "MyStruct"
    is_sized: bool      # True for Box<T>, False for Box<str>, Box<[T]>
    is_primitive: bool  # True for i32, u64, etc.
    is_string: bool     # True for Box<str>
    is_slice: bool      # True for Box<[T]>
    is_dyn: bool        # True for Box<dyn Trait>
    elem_type: Optional[str] = None  # For slices: element type
    byte_size: int = 0  # Size of inner type (0 if unsized)


def detect_inner_type(q: Q) -> BoxInnerType:
    """
    Detect what type is inside a Box<T>.

    Uses LLDB's type system rather than string parsing when possible.

    LLDB represents Box differently based on inner type:
    - Box<sized T>: Shows as `T *` (pointer), pointee_type gives T
    - Box<str>: Shows full Rust type with data_ptr/length fields
    - Box<[T]>: Shows full Rust type with data_ptr/length fields
    """
    type_name = q.type_name() or ""

    # Check if LLDB sees this as a raw pointer (thin Box)
    if q.is_pointer():
        # Thin pointer - LLDB shows as T*, get T from pointee
        inner_name = q.pointee_type() or "?"
        # Map C type names back to Rust
        c_to_rust = {
            'int': 'i32', 'unsigned int': 'u32',
            'long': 'i64', 'unsigned long': 'u64',
            'short': 'i16', 'unsigned short': 'u16',
            'char': 'i8', 'unsigned char': 'u8',
            'float': 'f32', 'double': 'f64',
        }
        inner_name = c_to_rust.get(inner_name, inner_name)

        # Get size from pointee
        # For now, use deref to get the child and its size
        deref = q.deref()
        byte_size = deref.byte_size() if deref.is_valid() else 0

        return BoxInnerType(
            name=inner_name,
            is_sized=True,
            is_primitive=inner_name in {'i8', 'i16', 'i32', 'i64', 'u8', 'u16', 'u32', 'u64', 'f32', 'f64', 'bool'},
            is_string=False,
            is_slice=False,
            is_dyn=False,
            elem_type=None,
            byte_size=byte_size,
        )

    # Fat pointer - LLDB preserves Rust type name
    # Extract inner type from "alloc::boxed::Box<str, alloc::alloc::Global>"
    inner_name = q.inner_type_name() or "?"
    # Clean up allocator suffix if present
    if ", alloc::" in inner_name:
        inner_name = inner_name.split(", alloc::")[0]

    is_str = inner_name == "str"
    is_slice = inner_name.startswith("[")
    is_dyn = inner_name.startswith("dyn ")

    # For slices, extract element type
    elem_type = None
    if is_slice and "]" in inner_name:
        elem_type = inner_name[1:inner_name.index("]")].strip()

    return BoxInnerType(
        name=inner_name,
        is_sized=False,
        is_primitive=False,
        is_string=is_str,
        is_slice=is_slice,
        is_dyn=is_dyn,
        elem_type=elem_type,
        byte_size=0,  # Unsized
    )


# ============================================================================
# Box Reader
# ============================================================================

def read_box_q(q: Q, ctx: DebugContext, max_bytes: int = 512) -> Optional[BoxState]:
    """
    Read Box<T> using query system.

    This is a cleaner implementation that:
    1. Uses Q for navigation with automatic fallbacks
    2. Detects inner type from LLDB's type system
    3. Handles fat/thin pointers based on LLDB's representation
    """
    if q.is_err():
        return None

    inner = detect_inner_type(q)

    if inner.is_sized:
        # Thin pointer: LLDB sees Box<T> as T*
        # The Q value itself is the pointer
        ptr_result = q.unsigned()
        if ptr_result.is_err():
            return None
        ptr = ptr_result.value

        if not ctx.looks_like_ptr(ptr):
            return None

        # Read inner data - size comes from type detection
        inner_size = inner.byte_size if inner.byte_size > 0 else 8
        read_size = min(inner_size, max_bytes)
        data = ctx.read_bytes(ptr, read_size) if read_size > 0 else b""

        return BoxState(
            ptr=ptr,
            len=inner_size,
            data=data,
            source="thin_ptr",
            inner_type=inner.name,
            is_fat=False,
        )

    else:
        # Fat pointer: LLDB preserves Rust type with data_ptr/length fields
        ptr_result = q.child("data_ptr").unsigned()
        len_result = q.child("length").unsigned()

        if ptr_result.is_err():
            # Fallback to raw memory
            addr = q.address().unwrap_or(0)
            ptr = ctx.read_ptr(addr)
            ln = ctx.read_u64(addr + 8)
        else:
            ptr = ptr_result.value
            ln = len_result.unwrap_or(0)

        if not ctx.looks_like_ptr(ptr):
            return None

        read_size = min(ln, max_bytes)
        data = ctx.read_bytes(ptr, read_size) if read_size > 0 else b""

        return BoxState(
            ptr=ptr,
            len=ln,
            data=data,
            source="fat_ptr",
            inner_type=inner.name,
            is_fat=True,
        )


# ============================================================================
# Smart Box Formatter
# ============================================================================

def format_box_smart(state: BoxState, inner: BoxInnerType) -> str:
    """
    Format Box output based on detected inner type.

    Uses pattern matching on inner type to choose formatting.
    """
    header = f"Box<{inner.name}> ptr=0x{state.ptr:x}"

    if inner.is_string:
        # Format as string
        text = state.data.decode('utf-8', errors='replace')
        return f'{header} len={state.len}\n"{text}"'

    elif inner.is_slice:
        # Format as array
        header += f" len={state.len}"
        if inner.elem_type in ('u8', 'i8'):
            # Show as hex for byte arrays
            hex_preview = ' '.join(f'{b:02x}' for b in state.data[:32])
            return f"{header}\n[{hex_preview}...]"
        else:
            return f"{header}\n(slice data)"

    elif inner.is_primitive:
        # Show the value
        import struct
        value = 0
        if len(state.data) == 1:
            value = state.data[0]
        elif len(state.data) == 2:
            value = struct.unpack('<H', state.data[:2])[0]
        elif len(state.data) == 4:
            value = struct.unpack('<I', state.data[:4])[0]
        elif len(state.data) >= 8:
            value = struct.unpack('<Q', state.data[:8])[0]
        return f"{header} = {value} (0x{value:x})"

    else:
        # Struct or unknown - show hexdump
        hex_preview = ' '.join(f'{b:02x}' for b in state.data[:64])
        return f"{header} ({len(state.data)} bytes)\n{hex_preview}"
