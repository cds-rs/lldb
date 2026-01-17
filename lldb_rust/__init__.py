# lldb_rust/__init__.py
# LLDB Rust debugging commands package

# Core types available without lldb dependency
from .result import Result
from .ports import Value, DebugContext, CommandResult, CommandExecutor
from .session import (
    Step, Session, SessionMeta,
    get_session, reset_session,
    find_project_root, slugify, ensure_session_dir,
)
from .core import TypeState, VecState, StringState, StrState, SliceState, BoxState

# Formatters (no lldb dependency)
from .formatters import (
    DUMP_SUMMARY, DUMP_BYTE, DUMP_HALF, DUMP_WORD, DUMP_GIANT,
    format_hexdump,
    format_vec_summary, format_vec_preview, format_vec_output,
    format_string_preview, format_string_output,
    format_str_preview, format_str_output,
    format_slice_preview, format_slice_output,
    format_box_preview, format_box_output,
)

# Only import lldb-dependent modules when lldb is available
# This allows runner.py to be used standalone without lldb at import time
try:
    import lldb
    _HAS_LLDB = True
except ImportError:
    _HAS_LLDB = False

if _HAS_LLDB:
    from .adapters import (
        LLDBValue, LLDBContext, LLDBCommandExecutor,
        get_binary_path, get_relative_binary_path, capture_breakpoints,
    )
    from . import hexarch
    from . import memory
    from . import expressions
    from . import types
    from . import formatting
    from . import context
    from . import commands
