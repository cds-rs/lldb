# lldb_rust/hexarch/watchpoints.py
"""Watchpoint management for Rust types.

LLDB-dependent module.
"""

from typing import Dict, List, Tuple, Optional

import lldb

from ..registry import lldb_callback


# ============================================================================
# Watch Paths Configuration
# ============================================================================

# Watch paths for different types (to find pointer to watch)
TYPE_WATCH_PATHS = {
    "Vec": [
        "buf.ptr.pointer",      # Modern layout
        "buf.ptr.pointer.pointer",
        "pointer.pointer",
        "ptr.pointer",
    ],
    "String": [
        "vec.buf.ptr.pointer",
        "vec.buf.ptr.pointer.pointer",
        "vec.pointer.pointer",
        "vec.ptr.pointer",
    ],
}

# Paths to find pointer address for watchpoint
_VEC_PTR_PATHS = [
    ".buf.inner.ptr.pointer.pointer",
    ".buf.inner.ptr.pointer",
    ".buf.ptr.pointer.pointer",
    ".buf.ptr.pointer",
]

_STRING_PTR_PATHS = [
    ".vec.buf.inner.ptr.pointer.pointer",
    ".vec.buf.inner.ptr.pointer",
    ".vec.buf.ptr.pointer.pointer",
    ".vec.buf.ptr.pointer",
]


# ============================================================================
# State
# ============================================================================

# Track active watchpoints: "type:sym" -> wp_id
_WATCHPOINTS: Dict[str, int] = {}

# Watchpoint state: wp_id -> {sym, watch_addr, type}
_WATCH_STATE: Dict[int, Dict] = {}


def get_watch_state() -> Dict[int, Dict]:
    """Get the watchpoint state dict."""
    return _WATCH_STATE


# ============================================================================
# Helpers
# ============================================================================

def _get_watch_addr(val, paths: List[str]) -> Tuple[int, int]:
    """Get address to watch from value using paths."""
    for path in paths:
        child = val.child_at_path(path)
        if child:
            addr = child.address()
            if addr and addr != 0:
                return addr, 8
    # Fallback to value address
    addr = val.address()
    return (addr, 8) if addr else (0, 0)


# ============================================================================
# Watchpoint Management
# ============================================================================

def add_watchpoint(debugger, exe_ctx, type_label: str, sym: str, state, ctx) -> Optional[int]:
    """Add a watchpoint on the type's pointer. Returns watchpoint ID or None."""
    paths = TYPE_WATCH_PATHS.get(type_label)
    if not paths:
        return None

    key = "%s:%s" % (type_label, sym)
    if key in _WATCHPOINTS:
        return None  # Already watching

    target = exe_ctx.target
    if not target or not target.IsValid():
        return None

    val = ctx.eval(sym)
    watch_addr, watch_size = _get_watch_addr(val, paths)
    if watch_addr == 0:
        return None

    error = lldb.SBError()
    wp = target.WatchAddress(watch_addr, watch_size, False, True, error)
    if not wp or not wp.IsValid():
        return None

    wp_id = wp.GetID()
    _WATCHPOINTS[key] = wp_id
    _WATCH_STATE[wp_id] = {'sym': sym, 'type': type_label}

    # Set callback
    debugger.HandleCommand(
        'watchpoint command add -o "script lldb_rust_init.rwatch_hit(%d)" %d' % (wp_id, wp_id)
    )

    return wp_id


def remove_watchpoint(debugger, type_label: str, sym: str) -> bool:
    """Remove a watchpoint. Returns True if removed."""
    key = "%s:%s" % (type_label, sym)
    wp_id = _WATCHPOINTS.pop(key, None)
    if wp_id is None:
        return False

    debugger.HandleCommand("watchpoint delete %d" % wp_id)
    _WATCH_STATE.pop(wp_id, None)
    return True


@lldb_callback("rwatch_hit")
def rwatch_hit(wp_id: int):
    """Callback when any type watchpoint triggers."""
    info = _WATCH_STATE.get(wp_id)
    if info:
        type_label = info['type']
        sym = info['sym']
        cmd = "r%s" % type_label.lower()  # Vec -> rvec, String -> rstring
        print("\n%s '%s' pointer changed - run `%s %s --diff`" % (type_label, sym, cmd, sym))
    else:
        print("\nWatchpoint %d hit" % wp_id)


def clear_watchpoints(debugger):
    """Clear all watchpoints."""
    debugger.HandleCommand("watchpoint delete")
    _WATCHPOINTS.clear()
    _WATCH_STATE.clear()
