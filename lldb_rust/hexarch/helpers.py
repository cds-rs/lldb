# lldb_rust/hexarch/helpers.py
"""Helper commands for Rust debugging.

LLDB-dependent module.
"""

from typing import Tuple, Optional

import lldb

from ..registry import lldb_command
from ..core import read_vec, read_string, read_str, read_slice, read_box, read_struct
from ..adapters import LLDBContext, LLDBValue
from ..formatters import format_struct_output

from .type_commands import rvec, rstring, rstr, rslice, rbox
from .watchpoints import get_watch_state


# ============================================================================
# Navigation Commands (recorded to session)
# ============================================================================

from ..session import get_session


def _get_frame(debugger):
    """Get current frame from debugger."""
    target = debugger.GetSelectedTarget()
    if not target or not target.IsValid():
        return None
    process = target.GetProcess()
    if not process or not process.IsValid():
        return None
    thread = process.GetSelectedThread()
    if not thread or not thread.IsValid():
        return None
    frame = thread.GetFrameAtIndex(0)
    if not frame or not frame.IsValid():
        return None
    return frame


def _get_location(debugger) -> str:
    """Get current source location as file:line."""
    frame = _get_frame(debugger)
    if not frame:
        return "?"
    line_entry = frame.GetLineEntry()
    if not line_entry.IsValid():
        return "?"
    return "%s:%d" % (line_entry.GetFileSpec().GetFilename(), line_entry.GetLine())


def _get_source_context(debugger, context_lines: int = 3) -> str:
    """Get source code context around current line."""
    import os

    frame = _get_frame(debugger)
    if not frame:
        return ""

    line_entry = frame.GetLineEntry()
    if not line_entry.IsValid():
        return ""

    file_spec = line_entry.GetFileSpec()
    current_line = line_entry.GetLine()

    if not file_spec.IsValid() or current_line == 0:
        return ""

    full_path = os.path.join(file_spec.GetDirectory() or "", file_spec.GetFilename() or "")
    if not full_path or not os.path.exists(full_path):
        return ""

    try:
        with open(full_path, 'r') as f:
            lines = f.readlines()
    except Exception:
        return ""

    start = max(0, current_line - context_lines - 1)
    end = min(len(lines), current_line + context_lines)

    result = []
    for i in range(start, end):
        line_num = i + 1
        prefix = "->" if line_num == current_line else "  "
        result.append("%s %4d  %s" % (prefix, line_num, lines[i].rstrip()))

    return "\n".join(result)


# Register navigation commands
from ..registry import COMMANDS

# (short_alias, lldb_cmd, description)
_NAV_COMMANDS = {
    'rn': ('n', 'thread step-over', 'Step over'),
    'rs': ('s', 'thread step-in', 'Step into'),
    'rc': ('c', 'process continue', 'Continue'),
    'rni': ('ni', 'thread step-inst-over', 'Step over instruction'),
    'rsi': ('si', 'thread step-inst', 'Step into instruction'),
    'ro': ('finish', 'thread step-out', 'Step out'),
}


def _make_nav_command(short: str, lldb_cmd: str, description: str):
    """Factory for navigation commands that record to session."""
    def command(debugger, command_str, exe_ctx, result, internal_dict):
        # Execute navigation
        debugger.HandleCommand(lldb_cmd)
        # Get new location and source context (must re-query after step)
        loc = _get_location(debugger)
        src = _get_source_context(debugger)
        # Record to session (use short alias in command, full in equiv)
        get_session().record(
            command=short,
            why=description,
            lldb_equiv=lldb_cmd,
            output=loc,
            location=loc,
            source_context=src,
        )
    return command


for cmd_name, (short, lldb_cmd, desc) in _NAV_COMMANDS.items():
    COMMANDS[cmd_name] = (_make_nav_command(short, lldb_cmd, desc), "navigation")


# ============================================================================
# Frame Navigation
# ============================================================================

STDLIB_PATTERNS = ('alloc::', 'core::', 'std::', 'rust_begin_unwind', 'rust_panic', '__rust_', '_rust_')


def _is_stdlib_frame(func_name: str) -> bool:
    """Check if function name belongs to Rust stdlib."""
    return not func_name or any(p in func_name for p in STDLIB_PATTERNS)


def _step_to_user_code(thread, process, max_frames: int) -> Tuple[Optional[str], Optional[Tuple[str, str]]]:
    """Step out until user code. Returns (error_msg, None) or (None, (func_name, loc))."""
    for _ in range(max_frames):
        frame = thread.GetFrameAtIndex(0)
        if not frame or not frame.IsValid():
            return "no valid frame", None

        func_name = frame.GetFunctionName() or ""
        if not _is_stdlib_frame(func_name):
            line_entry = frame.GetLineEntry()
            loc = "%s:%d" % (line_entry.GetFileSpec().GetFilename() or "", line_entry.GetLine())
            return None, (func_name, loc)

        thread.StepOut()
        if process.GetState() == lldb.eStateExited:
            return "process exited", None

    return "reached max frames (%d) without finding user code" % max_frames, None


@lldb_command("rup", category="navigation")
def rup(debugger, command, exe_ctx, result, internal_dict):
    """rup [n] - Step out to user code (skips std/alloc/core). n=frame limit."""
    args = command.strip().split()
    max_frames = int(args[0], 0) if args else 20

    target = debugger.GetSelectedTarget()
    process = target.GetProcess() if target else None
    thread = process.GetSelectedThread() if process else None

    if not thread or not thread.IsValid():
        result.PutCString("no valid thread")
        return

    error, found = _step_to_user_code(thread, process, max_frames)
    if error:
        result.PutCString(error)
    else:
        func_name, loc = found
        print("Stopped at user code: %s\n  %s" % (func_name, loc))


# ============================================================================
# Auto-detect Command
# ============================================================================

def _detect_rust_type(type_name: str) -> Tuple[Optional[str], Optional[callable]]:
    """Detect Rust type from type name, return (label, handler)."""
    # Order matters - check more specific patterns first
    patterns = [
        ("&str" in type_name, "str_ref", rstr),
        ("String" in type_name and "Box" not in type_name, "string", rstring),
        ("Vec<" in type_name, "vec", rvec),
        ("Box<str" in type_name, "box_str", rbox),
        ("Box<[" in type_name, "box_slice", rbox),
        ("Box<" in type_name, "box", rbox),
        ("&[" in type_name, "slice", rslice),
    ]
    for condition, label, handler in patterns:
        if condition:
            return label, handler
    return None, None


@lldb_command("rinspect", category="types")
def rinspect(debugger, command, exe_ctx, result, internal_dict):
    """
    rinspect <symbol>

    Auto-detect Rust type and dispatch to appropriate command.
    """
    sym = command.strip()
    if not sym:
        result.PutCString("usage: rinspect <symbol>")
        return

    try:
        ctx = LLDBContext(exe_ctx)
        type_name = ctx.eval(sym).type_name()

        label, handler = _detect_rust_type(type_name)
        if handler:
            print("[%s: %s]" % (label, type_name))
            handler(debugger, sym, exe_ctx, result, internal_dict)
        else:
            # Fall back to struct inspection for unknown types
            print("[struct: %s]" % type_name)
            rstruct(debugger, sym, exe_ctx, result, internal_dict)

    except Exception as e:
        result.PutCString("error: %s" % e)


# ============================================================================
# Vec Element Access
# ============================================================================

@lldb_command("xv", category="types")
def xv(debugger, command, exe_ctx, result, internal_dict):
    """
    xv <vec_expr> [index] [count]

    Read elements from a Rust Vec<T> by index.

    Examples:
      xv victor       # element 0
      xv victor 1     # element 1
      xv victor 0 4   # elements 0..4
    """
    args = command.strip().split()
    if not args:
        result.PutCString("usage: xv <vec_expr> [index] [count]")
        return

    vec_expr = args[0]
    index = int(args[1], 0) if len(args) > 1 else 0
    count = int(args[2], 0) if len(args) > 2 else 1

    try:
        ctx = LLDBContext(exe_ctx)
        state = read_vec(ctx, vec_expr)

        if state is None:
            result.PutCString("%s: could not interpret Vec" % vec_expr)
            return

        if index < 0 or index >= state.len:
            result.PutCString("index %d out of bounds (len=%d)" % (index, state.len))
            return

        # Clamp count
        max_count = state.len - index
        if count > max_count:
            count = max_count

        addr = state.ptr + index * state.elem_size

        print("%s[%d..%d]: Vec<%s> ptr=0x%x len=%d cap=%d @ 0x%x" % (
            vec_expr, index, index + count, state.elem_type,
            state.ptr, state.len, state.cap, addr
        ))
        debugger.HandleCommand("memory read -f x -s %d -c %d 0x%x" % (
            state.elem_size, count, addr
        ))

    except Exception as e:
        result.PutCString("error: %s" % e)


# ============================================================================
# Generic Watchpoint Commands
# ============================================================================

def _parse_watch_mode(mode: str) -> Optional[str]:
    """Parse watch mode string to LLDB watch type."""
    modes = {'r': 'read', 'w': 'write', 'rw': 'read_write'}
    return modes.get(mode.lower())


def _round_to_power_of_2(size: int, max_size: int = 8) -> int:
    """Round size to nearest power of 2 for watchpoint."""
    size = min(size, max_size)
    if size > 4: return 8
    if size > 2: return 4
    if size > 1: return 2
    return 1


@lldb_command("rwatch", category="watchpoints")
def rwatch(debugger, command, exe_ctx, result, internal_dict):
    """
    rwatch <mode> <symbol>

    Set hardware watchpoint on a Rust variable.
    Modes: r (read), w (write), rw (read+write)
    """
    args = command.strip().split()
    if len(args) < 2:
        result.PutCString("usage: rwatch <r|w|rw> <symbol>")
        return

    watch_type = _parse_watch_mode(args[0])
    if not watch_type:
        result.PutCString("invalid mode '%s': use r, w, or rw" % args[0])
        return

    sym = args[1]
    try:
        ctx = LLDBContext(exe_ctx)
        val = ctx.eval(sym)
        addr = val.address() or ctx.address_of(sym)
        if addr == 0:
            result.PutCString("%s: could not get address" % sym)
            return

        size = val.byte_size()
        print("%s: %s @ 0x%x (%d bytes)" % (sym, val.type_name(), addr, size))

        # Set watchpoints (max 8 bytes each, power-of-2 aligned)
        offset, wp_count = 0, 0
        while offset < size:
            chunk_size = _round_to_power_of_2(size - offset)
            debugger.HandleCommand(
                "watchpoint set expression -w %s -s %d -- 0x%x" % (watch_type, chunk_size, addr + offset)
            )
            wp_count += 1
            offset += chunk_size

        print("Set %d watchpoint(s) for %s on %s" % (wp_count, watch_type, sym))

    except Exception as e:
        result.PutCString("error: %s" % e)


@lldb_command("rwatchdel", category="watchpoints")
def rwatchdel(debugger, command, exe_ctx, result, internal_dict):
    """
    rwatchdel [id|all]

    Delete watchpoints. No args lists them.
    """
    args = command.strip().split()
    watch_state = get_watch_state()

    if not args:
        debugger.HandleCommand("watchpoint list")
        return

    if args[0].lower() == 'all':
        debugger.HandleCommand("watchpoint delete")
        watch_state.clear()
    else:
        try:
            wp_id = int(args[0])
            debugger.HandleCommand("watchpoint delete %d" % wp_id)
            watch_state.pop(wp_id, None)
        except ValueError:
            result.PutCString("usage: rwatchdel [id|all]")


# ============================================================================
# Struct Inspection
# ============================================================================

@lldb_command("rstruct", category="types")
def rstruct(debugger, command, exe_ctx, result, internal_dict):
    """
    rstruct <symbol>

    Inspect a Rust struct, recursively showing all fields.

    Rust's ownership model guarantees no circular references in owned data,
    so the reader traverses without cycle detection. Known types (Vec, String,
    Box, etc.) are formatted with their specialized readers.

    Example:
        (lldb) rstruct point
        Point @ 0x16fdfda00 (8 bytes) {
          x: i32 = 10
          y: i32 = 20
        }
    """
    args = command.strip().split()
    if not args:
        result.PutCString("usage: rstruct <symbol>")
        return

    sym = args[0]
    try:
        ctx = LLDBContext(exe_ctx)
        state = read_struct(ctx, sym)

        if state is None:
            result.PutCString("%s: could not interpret struct" % sym)
            return

        output = "%s: %s" % (sym, format_struct_output(state))
        print(output)

    except Exception as e:
        result.PutCString("error: %s" % e)


# ============================================================================
# Frame Variables
# ============================================================================

def _short_type(type_name: str, max_len: int = 20) -> str:
    """Shorten type for display: 'alloc::vec::Vec<i32>' -> 'Vec<i32>'"""
    # Strip common Rust prefixes
    prefixes = ('alloc::vec::', 'alloc::string::', 'alloc::boxed::',
                'core::option::', 'core::result::', 'std::')
    for prefix in prefixes:
        type_name = type_name.replace(prefix, '')
    # Truncate if still too long
    if len(type_name) > max_len:
        return type_name[:max_len - 1] + '…'
    return type_name


def _make_preview(ctx, val: LLDBValue, type_name: str, label: str) -> str:
    """One-line preview based on detected type."""
    try:
        if label == 'vec':
            state = read_vec(ctx, val)
            if state:
                elem_preview = ""
                if state.elem_type in ('u8', 'i8') and state.len > 0:
                    preview = state.data[:min(20, state.len)]
                    elem_preview = " " + repr(bytes(preview))
                return "len=%d cap=%d%s" % (state.len, state.cap, elem_preview)
        elif label == 'string':
            state = read_string(ctx, val)
            if state:
                text = state.data.decode('utf-8', errors='replace')[:30]
                if len(state.data) > 30:
                    text += '…'
                return '"%s" (%d bytes)' % (text, state.len)
        elif label == 'str_ref':
            state = read_str(ctx, val)
            if state:
                text = state.data.decode('utf-8', errors='replace')[:30]
                if len(state.data) > 30:
                    text += '…'
                return '"%s" (%d bytes)' % (text, state.len)
        elif label == 'slice':
            state = read_slice(ctx, val)
            if state:
                return "len=%d @ 0x%x" % (state.len, state.ptr)
        elif label in ('box', 'box_str', 'box_slice'):
            state = read_box(ctx, val)
            if state:
                if hasattr(state, 'len'):
                    return "ptr=0x%x len=%d" % (state.ptr, state.len)
                return "ptr=0x%x" % state.ptr
    except Exception:
        pass

    # Fallback: try to get a simple value or struct preview
    return _struct_preview(val)


def _struct_preview(val: LLDBValue, max_fields: int = 3) -> str:
    """Generate a brief struct preview from fields."""
    try:
        sbval = val._value  # Access underlying SBValue
        num_children = sbval.GetNumChildren()
        if num_children == 0:
            # Primitive or no children - try to get summary
            summary = sbval.GetSummary() or sbval.GetValue()
            return summary if summary else "?"

        fields = []
        for i in range(min(num_children, max_fields)):
            child = sbval.GetChildAtIndex(i)
            name = child.GetName() or str(i)
            value = child.GetValue() or child.GetSummary() or "…"
            fields.append("%s: %s" % (name, value))

        suffix = ", …" if num_children > max_fields else ""
        return "{ %s%s }" % (", ".join(fields), suffix)
    except Exception:
        return "?"


@lldb_command("rvars", category="types")
def rvars(debugger, command, exe_ctx, result, internal_dict):
    """
    rvars [-v] [-a] [var1 var2 ...]

    Show frame variables with Rust-aware formatting.

    Flags:
      -v    Verbose (full rinspect per variable)
      -a    Include function arguments (default: locals only)

    Examples:
      rvars           # Summary of all locals
      rvars -a        # Include arguments
      rvars -v        # Verbose output for all
      rvars mike v    # Only show 'mike' and 'v'
      rvars -v mike   # Verbose output for 'mike'
    """
    frame = exe_ctx.GetFrame()
    if not frame or not frame.IsValid():
        result.PutCString("error: no valid frame")
        return

    # Parse flags and specific variable names
    args = command.strip().split()
    verbose = '-v' in args
    include_args = '-a' in args
    specific = [a for a in args if not a.startswith('-')]

    # Get variables
    variables = frame.GetVariables(
        include_args,  # arguments
        True,          # locals
        False,         # statics
        True           # in_scope_only
    )

    if not variables or variables.GetSize() == 0:
        result.PutCString("no variables in scope")
        return

    # Filter if specific names given
    if specific:
        var_list = [v for v in variables if v.GetName() in specific]
        if not var_list:
            result.PutCString("no matching variables: %s" % ", ".join(specific))
            return
    else:
        var_list = list(variables)

    # Print header
    func = frame.GetFunctionName() or "?"
    line_entry = frame.GetLineEntry()
    if line_entry.IsValid():
        filename = line_entry.GetFileSpec().GetFilename() or "?"
        line_num = line_entry.GetLine()
        print("[frame: %s() at %s:%d]" % (func, filename, line_num))
    else:
        print("[frame: %s()]" % func)

    ctx = LLDBContext(exe_ctx)

    for var in var_list:
        name = var.GetName()
        val = LLDBValue(var)
        type_name = val.type_name()
        label, handler = _detect_rust_type(type_name)

        if verbose:
            # Full rinspect treatment
            print("\n%s:" % name)
            if handler:
                print("  [%s: %s]" % (label, type_name))
                handler(debugger, name, exe_ctx, result, internal_dict)
            else:
                print("  [struct: %s]" % type_name)
                rstruct(debugger, name, exe_ctx, result, internal_dict)
        else:
            # One-line summary
            short_type = _short_type(type_name)
            if label:
                preview = _make_preview(ctx, val, type_name, label)
            else:
                preview = _struct_preview(val)
            print("  %-14s %-20s %s" % (name, short_type, preview))