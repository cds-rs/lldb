# lldb_rust/query.py
"""Monadic query system for LLDB value navigation.

Inspired by jQuery's fluent API - chain operations on values with
automatic None propagation and fallback support.

Example:
    # Old way (lots of None checks)
    val = frame.EvaluateExpression(sym)
    if not val.IsValid():
        return None
    child = val.GetValueForExpressionPath(".0.pointer")
    if not child or not child.IsValid():
        return None
    ptr = child.GetValueAsUnsigned()

    # New way (fluent chain)
    ptr = Q(frame, sym).nav(".0.pointer").unsigned().value

    # With fallbacks
    ptr = Q(frame, sym).nav_any([".0.pointer", ".pointer", ".__0"]).unsigned().value

    # Pattern matching on inner type
    Q(frame, sym).unwrap_box().match({
        "str": lambda q: q.as_str_data(),
        "Vec": lambda q: q.as_vec_data(),
        "*": lambda q: q.raw_bytes(),
    })
"""

from typing import Optional, Callable, List, Dict, Any, TypeVar, Generic, Union
from dataclasses import dataclass

# Try to import lldb, but allow module to be imported without it
try:
    import lldb
    _HAS_LLDB = True
except ImportError:
    _HAS_LLDB = False


T = TypeVar('T')


@dataclass
class QResult(Generic[T]):
    """Result of a query operation - either a value or an error."""
    _value: Optional[T]
    _error: Optional[str]
    _path: List[str]  # Navigation path for debugging

    @classmethod
    def ok(cls, value: T, path: List[str] = None) -> 'QResult[T]':
        return cls(_value=value, _error=None, _path=path or [])

    @classmethod
    def err(cls, error: str, path: List[str] = None) -> 'QResult[T]':
        return cls(_value=None, _error=error, _path=path or [])

    @property
    def value(self) -> Optional[T]:
        return self._value

    @property
    def error(self) -> Optional[str]:
        return self._error

    def is_ok(self) -> bool:
        return self._error is None

    def is_err(self) -> bool:
        return self._error is not None

    def map(self, fn: Callable[[T], 'U']) -> 'QResult[U]':
        if self._error:
            return QResult.err(self._error, self._path)
        try:
            return QResult.ok(fn(self._value), self._path)
        except Exception as e:
            return QResult.err(str(e), self._path)

    def flat_map(self, fn: Callable[[T], 'QResult[U]']) -> 'QResult[U]':
        if self._error:
            return QResult.err(self._error, self._path)
        try:
            return fn(self._value)
        except Exception as e:
            return QResult.err(str(e), self._path)

    def or_else(self, fn: Callable[[], 'QResult[T]']) -> 'QResult[T]':
        """Try alternative if this failed."""
        if self.is_ok():
            return self
        return fn()

    def unwrap_or(self, default: T) -> T:
        return self._value if self.is_ok() else default

    def __repr__(self):
        if self.is_ok():
            return f"QResult.ok({self._value!r})"
        return f"QResult.err({self._error!r}, path={self._path})"


class Q:
    """
    Query builder for LLDB values.

    Provides a fluent interface for navigating Rust types in the debugger.
    All operations are lazy and composable.
    """

    def __init__(self, sbvalue, path: List[str] = None):
        """Wrap an SBValue for querying."""
        self._val = sbvalue
        self._path = path or []
        self._error = None

        if sbvalue is None or (hasattr(sbvalue, 'IsValid') and not sbvalue.IsValid()):
            self._error = "invalid value"

    @classmethod
    def from_frame(cls, frame, expr: str) -> 'Q':
        """Create Q from a frame and expression."""
        val = frame.EvaluateExpression(expr)
        return cls(val, path=[expr])

    @classmethod
    def from_eval(cls, ctx, expr: str) -> 'Q':
        """Create Q from a DebugContext and expression."""
        val = ctx.eval(expr)
        return cls(val.raw if hasattr(val, 'raw') else val, path=[expr])

    @classmethod
    def from_value(cls, value) -> 'Q':
        """Create Q from a Value port object (e.g., LLDBValue)."""
        raw = getattr(value, 'raw', None) or getattr(value, '_v', None)
        if raw is not None:
            return cls(raw, path=['value'])
        # Value doesn't have raw SBValue, create error Q
        q = cls(None, path=['value'])
        q._error = "Value has no raw SBValue"
        return q

    # ========================================================================
    # Predicates
    # ========================================================================

    def is_valid(self) -> bool:
        return self._error is None and self._val is not None

    def is_err(self) -> bool:
        return self._error is not None

    # ========================================================================
    # Navigation
    # ========================================================================

    def nav(self, path: str) -> 'Q':
        """Navigate to child via expression path (e.g., '.0.pointer')."""
        if self._error:
            return self

        child = self._val.GetValueForExpressionPath(path)
        new_path = self._path + [path]

        if not child or not child.IsValid():
            q = Q(None, new_path)
            q._error = f"path not found: {path}"
            return q

        return Q(child, new_path)

    def nav_any(self, paths: List[str]) -> 'Q':
        """Try multiple paths, return first success."""
        if self._error:
            return self

        for path in paths:
            result = self.nav(path)
            if result.is_valid():
                return result

        q = Q(None, self._path + [f"nav_any({paths})"])
        q._error = f"no valid path found in {paths}"
        return q

    def child(self, name: str) -> 'Q':
        """Navigate to named child member."""
        if self._error:
            return self

        child = self._val.GetChildMemberWithName(name)
        new_path = self._path + [f".{name}"]

        if not child or not child.IsValid():
            q = Q(None, new_path)
            q._error = f"child not found: {name}"
            return q

        return Q(child, new_path)

    def child_at(self, index: int) -> 'Q':
        """Navigate to child by index."""
        if self._error:
            return self

        child = self._val.GetChildAtIndex(index)
        new_path = self._path + [f"[{index}]"]

        if not child or not child.IsValid():
            q = Q(None, new_path)
            q._error = f"child not found at index {index}"
            return q

        return Q(child, new_path)

    def deref(self) -> 'Q':
        """Dereference pointer."""
        if self._error:
            return self

        deref = self._val.Dereference()
        new_path = self._path + ["*"]

        if not deref or not deref.IsValid():
            q = Q(None, new_path)
            q._error = "dereference failed"
            return q

        return Q(deref, new_path)

    # ========================================================================
    # Type Information
    # ========================================================================

    def type_name(self) -> Optional[str]:
        """Get type name."""
        if self._error:
            return None
        return self._val.GetTypeName() or ""

    def canonical_type(self) -> Optional[str]:
        """Get canonical type name (resolves typedefs)."""
        if self._error:
            return None
        t = self._val.GetType()
        return t.GetCanonicalType().GetName() if t else None

    def inner_type_name(self) -> Optional[str]:
        """Extract inner type from Box<T>, Vec<T>, etc."""
        import re
        type_name = self.type_name()
        if not type_name:
            return None
        # Match Box<T>, Vec<T>, Option<T>, etc.
        match = re.search(r'<([^<>]+)>$', type_name)
        return match.group(1).strip() if match else None

    def template_arg(self, index: int = 0) -> Optional[str]:
        """Get template argument type name at index."""
        if self._error:
            return None
        t = self._val.GetType()
        if t.GetNumberOfTemplateArguments() > index:
            arg_type = t.GetTemplateArgumentType(index)
            if arg_type.IsValid():
                return arg_type.GetName()
        return None

    def is_pointer(self) -> bool:
        """Check if type is a pointer."""
        if self._error:
            return False
        return self._val.GetType().IsPointerType()

    def pointee_type(self) -> Optional[str]:
        """Get pointee type if this is a pointer."""
        if self._error:
            return None
        t = self._val.GetType().GetPointeeType()
        return t.GetName() if t and t.IsValid() else None

    def byte_size(self) -> int:
        """Get byte size of value."""
        if self._error:
            return 0
        return self._val.GetByteSize()

    def num_children(self) -> int:
        """Get number of children."""
        if self._error:
            return 0
        return self._val.GetNumChildren()

    def name(self) -> Optional[str]:
        """Get name of this value (field name if child of struct)."""
        if self._error:
            return None
        return self._val.GetName()

    def children(self) -> List['Q']:
        """Get all children as Q objects."""
        if self._error:
            return []
        result = []
        for i in range(self._val.GetNumChildren()):
            child = self._val.GetChildAtIndex(i)
            if child and child.IsValid():
                result.append(Q(child, self._path + [f"[{i}]"]))
        return result

    # ========================================================================
    # Value Extraction
    # ========================================================================

    def unsigned(self) -> QResult[int]:
        """Get value as unsigned integer."""
        if self._error:
            return QResult.err(self._error, self._path)
        return QResult.ok(self._val.GetValueAsUnsigned(), self._path)

    def signed(self) -> QResult[int]:
        """Get value as signed integer."""
        if self._error:
            return QResult.err(self._error, self._path)
        return QResult.ok(self._val.GetValueAsSigned(), self._path)

    def address(self) -> QResult[int]:
        """Get load address of value."""
        if self._error:
            return QResult.err(self._error, self._path)
        addr = self._val.GetLoadAddress()
        if not _HAS_LLDB or addr == lldb.LLDB_INVALID_ADDRESS:
            return QResult.err("invalid address", self._path)
        return QResult.ok(addr, self._path)

    def address_of(self) -> QResult[int]:
        """Get address of the value (evaluate &expr)."""
        if self._error:
            return QResult.err(self._error, self._path)
        # Get the address by evaluating &value
        # This requires access to the frame which we don't have here
        # For now, use GetLoadAddress
        return self.address()

    # ========================================================================
    # Rust-specific helpers
    # ========================================================================

    def unwrap_box(self) -> 'Q':
        """Navigate into Box<T> to get the pointer value."""
        # Two cases:
        # 1. Thin pointer (Box<sized T>): LLDB sees as raw pointer, deref directly
        # 2. Fat pointer (Box<str>, Box<[T]>): Has data_ptr field

        # Try fat pointer field first
        fat_ptr = self.child("data_ptr")
        if fat_ptr.is_valid():
            return fat_ptr

        # For thin pointers, LLDB sees Box<T> as T*, so self IS the pointer
        if self.is_pointer():
            return self

        # Try legacy paths
        return self.nav_any([
            ".0.pointer.pointer",
            ".0.pointer",
            ".pointer.pointer",
            ".pointer",
            ".__0",
        ])

    def box_length(self) -> QResult[int]:
        """Get length for fat-pointer Box (Box<str>, Box<[T]>)."""
        return self.child("length").unsigned()

    def is_fat_box(self) -> bool:
        """Check if this is a fat-pointer Box."""
        return self.child("data_ptr").is_valid() and self.child("length").is_valid()

    def unwrap_option(self) -> 'Q':
        """Navigate into Some(T). Returns error Q if None."""
        # Option is a tagged union - check discriminant
        # This is simplified; real impl would check the tag
        return self.nav_any([".0", ".__0"])

    def unwrap_result(self) -> 'Q':
        """Navigate into Ok(T) or Err(E)."""
        return self.nav_any([".0", ".__0"])

    def vec_fields(self) -> QResult[tuple]:
        """
        Extract Vec<T> fields: (ptr, len, cap).

        Handles multiple Rust versions with different internal layouts:
        - Modern: buf.inner.ptr.pointer.pointer + buf.inner.cap.__0
        - Older: buf.ptr.pointer + buf.cap
        """
        # Pointer paths (most specific to least)
        ptr_paths = [
            ".buf.inner.ptr.pointer.pointer",  # Modern: Unique<T> -> NonNull<T> -> *const T
            ".buf.inner.ptr.pointer",          # NonNull might be transparent
            ".buf.ptr.pointer.pointer",        # Older with NonNull
            ".buf.ptr.pointer",                # Older direct
        ]
        ptr = self.nav_any(ptr_paths).unsigned()

        if ptr.is_err():
            return QResult.err(f"could not find vec ptr: {ptr.error}", self._path)

        # Length - direct child of Vec
        len_result = self.child("len").unsigned()
        if len_result.is_err():
            len_result = self.child("length").unsigned()

        # Capacity paths
        cap_paths = [
            ".buf.inner.cap.__0",  # Modern: Cap newtype wrapper
            ".buf.inner.cap",      # Cap might be transparent
            ".buf.cap",            # Older layout
        ]
        cap_result = self.nav_any(cap_paths).unsigned()

        if len_result.is_err():
            return QResult.err("could not extract vec len", self._path)
        if cap_result.is_err():
            return QResult.err("could not extract vec cap", self._path)

        return QResult.ok((ptr.value, len_result.value, cap_result.value), self._path)

    def string_fields(self) -> QResult[tuple]:
        """
        Extract String fields: (ptr, len, cap).

        String wraps Vec<u8>, so we navigate through .vec first.
        """
        # String has a .vec field containing Vec<u8>
        vec_q = self.child("vec")
        if vec_q.is_valid():
            return vec_q.vec_fields()
        # Fallback: maybe String is laid out like Vec directly
        return self.vec_fields()

    def slice_fields(self) -> QResult[tuple]:
        """
        Extract slice/&str fields: (ptr, len).

        Fat pointer with data_ptr and length fields.
        """
        ptr_result = self.child("data_ptr").unsigned()
        if ptr_result.is_err():
            ptr_result = self.child("pointer").unsigned()
        if ptr_result.is_err():
            ptr_result = self.child("ptr").unsigned()

        len_result = self.child("length").unsigned()
        if len_result.is_err():
            len_result = self.child("len").unsigned()

        if ptr_result.is_err():
            return QResult.err("could not find slice ptr", self._path)
        if len_result.is_err():
            return QResult.err("could not find slice len", self._path)

        return QResult.ok((ptr_result.value, len_result.value), self._path)

    # ========================================================================
    # Pattern matching
    # ========================================================================

    def match_type(self, patterns: Dict[str, Callable[['Q'], T]], default: Callable[['Q'], T] = None) -> Optional[T]:
        """
        Pattern match on type name.

        Example:
            q.match_type({
                "str": lambda q: format_str(q),
                "Vec": lambda q: format_vec(q),
                "*": lambda q: format_unknown(q),  # default
            })
        """
        type_name = self.type_name() or ""

        for pattern, handler in patterns.items():
            if pattern == "*":
                continue
            if pattern in type_name:
                return handler(self)

        # Default handler
        if "*" in patterns:
            return patterns["*"](self)
        if default:
            return default(self)

        return None

    # ========================================================================
    # Debug
    # ========================================================================

    def debug(self) -> str:
        """Return debug string showing navigation path and current state."""
        lines = [
            f"Q({' -> '.join(self._path)})",
            f"  valid: {self.is_valid()}",
            f"  error: {self._error}",
        ]
        if self.is_valid():
            lines.extend([
                f"  type: {self.type_name()}",
                f"  size: {self.byte_size()}",
                f"  children: {self.num_children()}",
            ])
        return "\n".join(lines)

    def __repr__(self):
        if self._error:
            return f"Q(err={self._error!r})"
        return f"Q({self.type_name()}, path={self._path})"


# ============================================================================
# Convenience functions
# ============================================================================

def query(frame, expr: str) -> Q:
    """Create a query from frame and expression."""
    return Q.from_frame(frame, expr)


def query_ctx(ctx, expr: str) -> Q:
    """Create a query from DebugContext and expression."""
    return Q.from_eval(ctx, expr)
