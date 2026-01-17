# lldb_rust/result.py
"""Result monad for composable error handling."""

from typing import Callable, Dict, Any, Optional, TypeVar, Generic

T = TypeVar('T')
U = TypeVar('U')


class Result(Generic[T]):
    """
    Result monad for composable error handling.

    Either Ok(value) or Err(message, context).
    Chains operations, short-circuits on error, preserves debug context.

    Example:
        result = Result.of(lambda: parse_data(raw))
        output = result.map(format).unwrap_or("(error)")
    """

    __slots__ = ('_value', '_error', '_context')

    def __init__(self, value: T = None, error: str = None, context: Dict[str, Any] = None):
        self._value = value
        self._error = error
        self._context = context or {}

    @classmethod
    def ok(cls, value: T) -> 'Result[T]':
        """Create a successful Result."""
        return cls(value=value)

    @classmethod
    def err(cls, msg: str, **context) -> 'Result[T]':
        """Create an error Result with optional context."""
        return cls(error=msg, context=context)

    @classmethod
    def of(cls, fn: Callable[[], T], **context) -> 'Result[T]':
        """Wrap a callable, capturing exceptions as Err."""
        try:
            value = fn()
            if value is None:
                return cls.err("returned None", **context)
            return cls.ok(value)
        except Exception as e:
            return cls.err(str(e), exception=type(e).__name__, **context)

    def is_ok(self) -> bool:
        return self._error is None

    def is_err(self) -> bool:
        return self._error is not None

    def map(self, fn: Callable[[T], U]) -> 'Result[U]':
        """Apply fn to value if Ok, pass through if Err."""
        if self._error:
            return self
        try:
            return Result.ok(fn(self._value))
        except Exception as e:
            return Result.err(str(e), exception=type(e).__name__, prev=self._context)

    def flat_map(self, fn: Callable[[T], 'Result[U]']) -> 'Result[U]':
        """Apply fn that returns Result, flatten."""
        if self._error:
            return self
        try:
            return fn(self._value)
        except Exception as e:
            return Result.err(str(e), exception=type(e).__name__, prev=self._context)

    def map_err(self, fn: Callable[[str], str]) -> 'Result[T]':
        """Transform error message if Err."""
        if self._error:
            return Result.err(fn(self._error), **self._context)
        return self

    def unwrap(self) -> T:
        """Get value or raise ValueError."""
        if self._error:
            raise ValueError(self._error)
        return self._value

    def unwrap_or(self, default: T) -> T:
        """Get value or return default."""
        return default if self._error else self._value

    def fold(self, on_ok: Callable[[T], U], on_err: Callable[[str, Dict], U]) -> U:
        """Handle both cases, return result."""
        if self._error:
            return on_err(self._error, self._context)
        return on_ok(self._value)

    @property
    def value(self) -> Optional[T]:
        """Get value if Ok, None if Err."""
        return self._value if not self._error else None

    @property
    def error(self) -> Optional[str]:
        """Get error message if Err, None if Ok."""
        return self._error

    @property
    def context(self) -> Dict[str, Any]:
        """Get error context dict."""
        return self._context

    def __repr__(self):
        if self._error:
            ctx = ", ".join("%s=%r" % kv for kv in self._context.items())
            return "Err(%r%s)" % (self._error, ", " + ctx if ctx else "")
        return "Ok(%r)" % (self._value,)

    def __bool__(self):
        """Allow `if result:` to check for Ok."""
        return self.is_ok()
