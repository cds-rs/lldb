# lldb_rust/hexarch/__init__.py
"""Hexagonal architecture module for Rust debugging commands.

Re-exports all components for backward compatibility.
"""

# Behaviors (decorators)
from .behaviors import (
    get_cache, clear_cache,
    cached, format_diff, compute_diff,
)

# Hooks (display hooks)
from .hooks import (
    add_display_hook, remove_display_hook,
    list_display_hooks, clear_display_hooks,
)

# Watchpoints
from .watchpoints import (
    TYPE_WATCH_PATHS,
    add_watchpoint, remove_watchpoint,
    rwatch_hit, get_watch_state, clear_watchpoints,
)

# Type commands (factory + generated)
from .type_commands import (
    TYPE_COMMENTARY,
    read_vec_cached, read_string_cached,
    make_type_command,
    rvec, rstring, rstr, rslice, rbox,
)

# Session commands (rsave, rshow, rclear) - registered via COMMANDS dict
from . import session_cmd  # noqa: F401 - registers commands on import

# Helper commands
from .helpers import (
    rup, rinspect, xv,
    rwatch, rwatchdel, rstruct,
)

# Re-export from parent package for convenience
from ..result import Result
from ..ports import Value, DebugContext, CommandResult, CommandExecutor
from ..session import Step, Session, SessionMeta, get_session, reset_session
from ..core import TypeState, VecState, StringState, StrState, SliceState, BoxState, InspectResult
from ..adapters import LLDBValue, LLDBContext, LLDBCommandExecutor
from ..formatters import (
    DUMP_SUMMARY, DUMP_BYTE, DUMP_HALF, DUMP_WORD, DUMP_GIANT,
    format_hexdump,
    format_vec_summary, format_vec_preview, format_vec_output,
    format_string_preview, format_string_output,
    format_str_preview, format_str_output,
    format_slice_preview, format_slice_output,
    format_box_preview, format_box_output,
)


__all__ = [
    # Behaviors
    'get_cache', 'clear_cache', 'cached', 'format_diff', 'compute_diff',
    # Hooks
    'add_display_hook', 'remove_display_hook', 'list_display_hooks', 'clear_display_hooks',
    # Watchpoints
    'TYPE_WATCH_PATHS', 'add_watchpoint', 'remove_watchpoint', 'rwatch_hit',
    'get_watch_state', 'clear_watchpoints',
    # Type commands
    'TYPE_COMMENTARY', 'read_vec_cached', 'read_string_cached', 'make_type_command',
    'rvec', 'rstring', 'rstr', 'rslice', 'rbox',
    # Session (rsave, rshow, rclear registered via COMMANDS)
    # Helpers
    'rup', 'rinspect', 'xv', 'rwatch', 'rwatchdel', 'rstruct',
    # Re-exports
    'Result', 'Value', 'DebugContext', 'CommandResult', 'CommandExecutor',
    'Step', 'Session', 'SessionMeta', 'get_session', 'reset_session',
    'TypeState', 'VecState', 'StringState', 'StrState', 'SliceState', 'BoxState', 'InspectResult',
    'LLDBValue', 'LLDBContext', 'LLDBCommandExecutor',
    'DUMP_SUMMARY', 'DUMP_BYTE', 'DUMP_HALF', 'DUMP_WORD', 'DUMP_GIANT',
    'format_hexdump',
    'format_vec_summary', 'format_vec_preview', 'format_vec_output',
    'format_string_preview', 'format_string_output',
    'format_str_preview', 'format_str_output',
    'format_slice_preview', 'format_slice_output',
    'format_box_preview', 'format_box_output',
]
