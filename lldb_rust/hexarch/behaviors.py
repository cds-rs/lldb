# lldb_rust/hexarch/behaviors.py
"""Composable behavior decorators for type readers.

Provides caching for history tracking.
"""

from typing import Callable, Dict, List, Any, Optional
from functools import wraps


# ============================================================================
# Cache Management
# ============================================================================

# Global caches - each symbol maps to a history list
_CACHES: Dict[str, Dict[str, List[Any]]] = {}


def get_cache(type_name: str) -> Dict[str, List[Any]]:
    """Get or create cache for a type."""
    if type_name not in _CACHES:
        _CACHES[type_name] = {}
    return _CACHES[type_name]


def clear_cache(type_name: str = None):
    """Clear cache for a type, or all caches if type_name is None."""
    if type_name:
        _CACHES.pop(type_name, None)
    else:
        _CACHES.clear()


# ============================================================================
# Cached Decorator
# ============================================================================

def cached(type_name: str):
    """
    Decorator: cache results as history by symbol name.

    Appends to history only if fingerprint differs from last snapshot.

    Usage:
        @cached("Vec")
        def read_vec(ctx, sym): ...
    """
    cache = get_cache(type_name)

    def decorator(fn):
        @wraps(fn)
        def wrapper(ctx, sym, *args, **kwargs):
            result = fn(ctx, sym, *args, **kwargs)
            if result is not None:
                history = cache.setdefault(sym, [])
                # Only append if different from last
                if not history or history[-1].fingerprint != result.fingerprint:
                    history.append(result)
            return result
        wrapper._cache = cache
        return wrapper
    return decorator


# ============================================================================
# Diff Formatting
# ============================================================================

def format_diff(type_name: str, old, new, format_fn: Callable) -> str:
    """Format diff between old and new states. Returns diff string."""
    changes = []
    if old.ptr != new.ptr:
        changes.append("  ptr: 0x%x -> 0x%x  [reallocated]" % (old.ptr, new.ptr))
    if old.len != new.len:
        delta = new.len - old.len
        sign = "+" if delta > 0 else ""
        changes.append("  len: %d -> %d  (%s%d)" % (old.len, new.len, sign, delta))
    if hasattr(old, 'cap') and hasattr(new, 'cap') and old.cap != new.cap:
        delta = new.cap - old.cap
        sign = "+" if delta > 0 else ""
        changes.append("  cap: %d -> %d  (%s%d)" % (old.cap, new.cap, sign, delta))

    if not changes:
        return "(no changes)"

    lines = ["--- %s diff ---" % type_name]
    if hasattr(old, 'cap'):
        lines.append("old: ptr=0x%x len=%d cap=%d" % (old.ptr, old.len, old.cap))
    else:
        lines.append("old: ptr=0x%x len=%d" % (old.ptr, old.len))
    lines.append("     %s" % format_fn(old))
    if hasattr(new, 'cap'):
        lines.append("new: ptr=0x%x len=%d cap=%d" % (new.ptr, new.len, new.cap))
    else:
        lines.append("new: ptr=0x%x len=%d" % (new.ptr, new.len))
    lines.append("     %s" % format_fn(new))
    lines.extend(changes)
    return "\n".join(lines)


def compute_diff(type_name: str, sym: str, format_fn: Callable) -> Optional[str]:
    """
    Compute diff for a symbol using cached history.

    Returns diff string, or message if not enough history.
    """
    cache = get_cache(type_name)
    history = cache.get(sym, [])

    if len(history) < 2:
        return "(need 2+ snapshots for diff, have %d)" % len(history)

    return format_diff(type_name, history[-2], history[-1], format_fn)
