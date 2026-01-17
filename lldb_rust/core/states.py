# lldb_rust/core/states.py
"""State classes for inspected Rust types.

These dataclasses hold the extracted state of Rust types (Vec, String, etc.)
in a debugger-agnostic format. They include fingerprinting for change detection.
"""

from dataclasses import dataclass
import hashlib


def _fingerprint(ptr: int, length: int, data: bytes, cap: int = None) -> int:
    """Compute fingerprint hash for change detection."""
    h = hashlib.md5()
    if cap is not None:
        h.update(b"%d:%d:%d:" % (ptr, length, cap))
    else:
        h.update(b"%d:%d:" % (ptr, length))
    h.update(data)
    return int(h.hexdigest()[:16], 16)


# ============================================================================
# Base State
# ============================================================================

@dataclass
class TypeState:
    """Base state for types with ptr/len/cap (Vec, String)."""
    ptr: int
    len: int
    cap: int
    data: bytes
    source: str  # where fields came from (type_info, raw, layout name)

    @property
    def fingerprint(self) -> int:
        """Hash for quick equality check (structural + content)."""
        return _fingerprint(self.ptr, self.len, self.data, self.cap)


# ============================================================================
# Concrete States
# ============================================================================

@dataclass
class VecState(TypeState):
    """State for Vec<T>."""
    elem_type: str = "?"
    elem_size: int = 0


@dataclass
class StringState(TypeState):
    """State for String (same layout as Vec<u8>)."""
    pass


@dataclass
class StrState:
    """State for &str (fat pointer: ptr + len, no cap)."""
    ptr: int
    len: int
    data: bytes
    source: str

    @property
    def fingerprint(self) -> int:
        return _fingerprint(self.ptr, self.len, self.data)


@dataclass
class SliceState:
    """State for &[T] (fat pointer: ptr + len, no cap)."""
    ptr: int
    len: int
    data: bytes
    source: str
    elem_type: str = "?"
    elem_size: int = 0

    @property
    def fingerprint(self) -> int:
        return _fingerprint(self.ptr, self.len, self.data)


@dataclass
class BoxState:
    """State for Box<T>.

    Thin pointer for sized T, fat pointer for unsized (str, [T], dyn).
    """
    ptr: int
    len: int  # For fat pointers (Box<str>, Box<[T]>), 0 for thin
    data: bytes
    source: str
    inner_type: str = "?"
    is_fat: bool = False  # True for Box<str>, Box<[T]>, Box<dyn ...>

    @property
    def fingerprint(self) -> int:
        return _fingerprint(self.ptr, self.len, self.data)


# ============================================================================
# Struct States
# ============================================================================

from typing import Any, List, Union

# Type alias for field values
FieldValue = Union[int, float, str, 'StructState', 'VecState', 'StringState', 'BoxState', None]


@dataclass
class FieldInfo:
    """A single field in a struct."""
    name: str
    type_name: str
    value: Any  # FieldValue - primitive, nested state, or pointer address
    size: int
    offset: int = 0  # Offset from struct start (if known)


@dataclass
class StructState:
    """State for a Rust struct.

    Rust's ownership model guarantees no circular references in owned data,
    so we can traverse without cycle detection. See ADR-009.
    """
    type_name: str
    address: int
    size: int
    fields: List[FieldInfo]
    source: str = "type_info"

    @property
    def fingerprint(self) -> int:
        """Hash based on address and field values."""
        h = hashlib.md5()
        h.update(b"%d:%d:" % (self.address, self.size))
        for f in self.fields:
            h.update(f"{f.name}:{f.value}:".encode())
        return int(h.hexdigest()[:16], 16)


# ============================================================================
# Inspect Result (composable output)
# ============================================================================

from dataclasses import field
from typing import Optional


@dataclass
class InspectResult:
    """Composable result from type inspection commands.

    Collects all output pieces so they can be printed once and recorded fully.
    """
    state: Any = None                                    # VecState, StringState, etc.
    output: str = ""                                     # Main formatted output
    diff: Optional[str] = None                           # Diff output if --diff
    notices: List[str] = field(default_factory=list)     # "watch: v (wp #1)", etc.
    error: Optional[str] = None                          # Error if interpretation failed

    def full_output(self) -> str:
        """Compose all pieces into final output string."""
        parts = []
        if self.output:
            parts.append(self.output)
        if self.diff:
            parts.append(self.diff)
        parts.extend(self.notices)
        return "\n".join(parts)

    def is_ok(self) -> bool:
        """True if inspection succeeded."""
        return self.error is None and self.state is not None
