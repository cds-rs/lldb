# lldb_rust/hexarch/hooks.py
"""Display hooks for auto-showing variables on stop.

LLDB-dependent module.
"""

import re
from typing import Dict, List, Tuple, Optional

import lldb


# Maps "cmd:sym" -> stop_hook_id
_DISPLAY_HOOKS: Dict[str, int] = {}


def add_display_hook(debugger, cmd: str, sym: str) -> Optional[int]:
    """Add a stop hook to display variable on every stop."""
    key = "%s:%s" % (cmd, sym)
    if key in _DISPLAY_HOOKS:
        return None  # Already displaying

    # Create stop hook command
    hook_cmd = "%s %s" % (cmd, sym)
    ret = lldb.SBCommandReturnObject()
    debugger.GetCommandInterpreter().HandleCommand(
        "target stop-hook add -o '%s'" % hook_cmd, ret
    )

    # Extract hook ID from output (LLDB prints "Stop hook #N added.")
    output = ret.GetOutput() or ""
    match = re.search(r'Stop hook #(\d+) added', output)
    if match:
        hook_id = int(match.group(1))
        _DISPLAY_HOOKS[key] = hook_id
        return hook_id

    # Fallback: use counter if we can't parse output
    hook_id = len(_DISPLAY_HOOKS) + 1
    _DISPLAY_HOOKS[key] = hook_id
    return hook_id


def remove_display_hook(debugger, cmd: str, sym: str) -> bool:
    """Remove a display hook."""
    key = "%s:%s" % (cmd, sym)
    hook_id = _DISPLAY_HOOKS.pop(key, None)
    if hook_id is None:
        return False

    debugger.HandleCommand("target stop-hook delete %d" % hook_id)
    return True


def list_display_hooks() -> List[Tuple[str, str, int]]:
    """List all display hooks as (cmd, sym, hook_id)."""
    result = []
    for key, hook_id in _DISPLAY_HOOKS.items():
        cmd, sym = key.split(":", 1)
        result.append((cmd, sym, hook_id))
    return result


def clear_display_hooks(debugger) -> int:
    """Clear all display hooks. Returns count removed."""
    count = len(_DISPLAY_HOOKS)
    for key, hook_id in list(_DISPLAY_HOOKS.items()):
        debugger.HandleCommand("target stop-hook delete %d" % hook_id)
    _DISPLAY_HOOKS.clear()
    return count
