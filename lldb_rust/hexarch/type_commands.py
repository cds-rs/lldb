# lldb_rust/hexarch/type_commands.py
"""Type inspection command factory and generated commands.

LLDB-dependent module.
"""

from typing import Callable, Optional

from ..registry import COMMANDS
from ..ports import DebugContext
from ..core import VecState, StringState, InspectResult, read_vec, read_string, read_str, read_slice, read_box
from ..session import get_session
from ..adapters import LLDBContext
from ..formatters import (
    DUMP_SUMMARY, DUMP_BYTE, DUMP_HALF, DUMP_WORD, DUMP_GIANT,
    format_vec_preview, format_vec_output,
    format_string_preview, format_string_output,
    format_str_output, format_slice_output, format_box_output,
)

from .behaviors import cached, compute_diff
from .hooks import add_display_hook, remove_display_hook
from .watchpoints import add_watchpoint, remove_watchpoint, TYPE_WATCH_PATHS


# ============================================================================
# Location & Source Context Helpers
# ============================================================================

def _get_location(exe_ctx) -> str:
    """Get current source location as file:line."""
    frame = exe_ctx.frame
    if not frame or not frame.IsValid():
        return ""
    line_entry = frame.GetLineEntry()
    if not line_entry.IsValid():
        return ""
    return "%s:%d" % (line_entry.GetFileSpec().GetFilename(), line_entry.GetLine())


def _get_source_context(exe_ctx, context_lines: int = 3) -> str:
    """Get source code context around current line.

    Returns snippet like:
       26      fn main() {
       27          let mike = Monster::new("Mike", 23, Power::Air);
    -> 28          let mut victor = vec![9_u32, 8, 7, 6];
       29          println!("victor: {victor:?}");
    """
    frame = exe_ctx.frame
    if not frame or not frame.IsValid():
        return ""

    line_entry = frame.GetLineEntry()
    if not line_entry.IsValid():
        return ""

    file_spec = line_entry.GetFileSpec()
    current_line = line_entry.GetLine()

    if not file_spec.IsValid() or current_line == 0:
        return ""

    # Get full path and read source file
    import os
    full_path = os.path.join(file_spec.GetDirectory() or "", file_spec.GetFilename() or "")
    if not full_path or not os.path.exists(full_path):
        return ""

    try:
        with open(full_path, 'r') as f:
            lines = f.readlines()
    except Exception:
        return ""

    # Calculate range (1-indexed to 0-indexed)
    start = max(0, current_line - context_lines - 1)
    end = min(len(lines), current_line + context_lines)

    # Format with line numbers and arrow
    result = []
    for i in range(start, end):
        line_num = i + 1
        prefix = "->" if line_num == current_line else "  "
        # Right-align line numbers
        result.append("%s %4d  %s" % (prefix, line_num, lines[i].rstrip()))

    return "\n".join(result)


# ============================================================================
# Composed Read Functions (with caching)
# ============================================================================

@cached("Vec")
def read_vec_cached(ctx: DebugContext, sym: str, max_bytes: int = 512) -> Optional[VecState]:
    """Read Vec with caching for history/diff support."""
    return read_vec(ctx, sym, max_bytes)


@cached("String")
def read_string_cached(ctx: DebugContext, sym: str, max_bytes: int = 1024) -> Optional[StringState]:
    """Read String with caching for history/diff support."""
    return read_string(ctx, sym, max_bytes)


# ============================================================================
# Commentary Templates
# ============================================================================

# Maps type_label -> (why_template, lldb_equiv_template)
TYPE_COMMENTARY = {
    "Vec": (
        "Inspect Vec<T> to see pointer, length, capacity, and elements",
        "expr -R -- ((uintptr_t*)&{sym})[0]  # ptr\n"
        "expr -R -- ((uintptr_t*)&{sym})[1]  # cap (or len, layout varies)\n"
        "expr -R -- ((uintptr_t*)&{sym})[2]  # len (or cap)\n"
        "memory read -count N -format x ((uintptr_t*)&{sym})[0]  # elements",
    ),
    "String": (
        "Inspect String to see pointer, length, capacity, and UTF-8 content",
        "expr -R -- ((uintptr_t*)&{sym})[0]  # ptr\n"
        "expr -R -- ((uintptr_t*)&{sym})[1]  # cap\n"
        "expr -R -- ((uintptr_t*)&{sym})[2]  # len\n"
        "memory read -format s ((uintptr_t*)&{sym})[0]  # content",
    ),
    "&str": (
        "Inspect &str fat pointer (ptr + len) and UTF-8 content",
        "expr -R -- ((uintptr_t*)&{sym})[0]  # ptr\n"
        "expr -R -- ((uintptr_t*)&{sym})[1]  # len\n"
        "memory read -format s ((uintptr_t*)&{sym})[0]  # content",
    ),
    "&[T]": (
        "Inspect slice fat pointer (ptr + len) and elements",
        "expr -R -- ((uintptr_t*)&{sym})[0]  # ptr\n"
        "expr -R -- ((uintptr_t*)&{sym})[1]  # len\n"
        "memory read -count N ((uintptr_t*)&{sym})[0]  # elements",
    ),
    "Box": (
        "Inspect Box<T> pointer and dereferenced content",
        "expr -R -- (uintptr_t){sym}  # ptr (thin) or ((uintptr_t*)&{sym})[0]\n"
        "memory read (uintptr_t){sym}  # content",
    ),
}


# ============================================================================
# Flag Parsing
# ============================================================================

def parse_flags(args, supports_diff=False, supports_watch=False):
    """Parse command flags. Returns (sym, flags_dict)."""
    flags = {
        'dump_mode': DUMP_SUMMARY,
        'show_diff': False,
        'add_watch': False,
        'remove_watch': False,
        'add_display': False,
        'remove_display': False,
        'debug': False,
    }
    sym = None

    dump_modes = {
        '-b': DUMP_BYTE,
        '-h': DUMP_HALF,
        '-w': DUMP_WORD,
        '-g': DUMP_GIANT,
    }

    for arg in args:
        if arg in dump_modes:
            flags['dump_mode'] = dump_modes[arg]
        elif arg in ('--diff', '--dif'):
            flags['show_diff'] = supports_diff
        elif arg in ('--watch', '--wat'):
            flags['add_watch'] = supports_watch
        elif arg in ('--nowatch', '--now'):
            flags['remove_watch'] = supports_watch
        elif arg in ('-d', '--display', '--dis'):
            flags['add_display'] = True
        elif arg in ('-D', '--nodisplay', '--nod'):
            flags['remove_display'] = True
        elif arg == '--debug':
            flags['debug'] = True
        elif not arg.startswith('-') and sym is None:
            sym = arg

    return sym, flags


# ============================================================================
# Command Factory
# ============================================================================

def make_type_command(
    read_fn: Callable,
    format_fn: Callable,
    cmd_name: str,
    type_label: str,
    supports_diff: bool = False,
    supports_watch: bool = False,
    preview_fn: Callable = None,
):
    """
    Unified factory for type inspection commands.

    Flags:
        -b           Byte hexdump (8-bit)
        -h           Half-word hexdump (16-bit)
        -w           Word hexdump (32-bit)
        -g           Giant hexdump (64-bit)
        --diff       Compare with previous snapshot
        --watch      Set watchpoint on pointer (+ inspect)
        --nowatch    Remove watchpoint
        -d, --display  Auto-display on stop (+ inspect)
        -D, --nodisplay    Remove auto-display
        --debug      Show diagnostic info
    """
    why_template, lldb_template = TYPE_COMMENTARY.get(type_label, ("", ""))
    watch_paths = TYPE_WATCH_PATHS.get(type_label, [])

    def command(debugger, command_str, exe_ctx, result, internal_dict):
        args = command_str.strip().split()
        if not args:
            result.PutCString("usage: %s <sym> [-b|-h|-w|-g] [--diff] [--watch] [-d]" % cmd_name)
            return

        sym, flags = parse_flags(args, supports_diff, supports_watch)
        if not sym:
            result.PutCString("usage: %s <sym> [-b|-h|-w|-g] [--diff] [--watch] [-d]" % cmd_name)
            return

        full_cmd = "%s %s" % (cmd_name, command_str.strip())
        location = _get_location(exe_ctx)
        source_context = _get_source_context(exe_ctx)

        # Handle removals (no inspection needed)
        if flags['remove_watch']:
            msg = "unwatch: %s" % sym
            if not remove_watchpoint(debugger, type_label, sym):
                msg += " (not active)"
            print(msg)
            if not flags['remove_display']:
                return

        if flags['remove_display']:
            msg = "undisplay: %s" % sym
            if not remove_display_hook(debugger, cmd_name, sym):
                msg += " (not active)"
            print(msg)
            return

        # Build InspectResult
        ctx = LLDBContext(exe_ctx)
        inspect = InspectResult()

        # Debug mode
        if flags['debug']:
            from ..query import Q
            val = ctx.eval(sym)
            q = Q.from_value(val)
            debug_lines = [
                "DEBUG %s '%s':" % (type_label, sym),
                "  type: %s" % q.type_name(),
                "  valid: %s" % q.is_valid(),
                "  addr: 0x%x" % q.address().unwrap_or(0),
                "  children: %d" % q.num_children(),
            ]
            if q.num_children() > 0:
                debug_lines.append("  child names: %s" % [c.name() for c in q.children()[:5]])
            if type_label == "Vec":
                fields = q.vec_fields()
                if fields.is_ok():
                    debug_lines.append("  vec_fields: ptr=0x%x len=%d cap=%d" % fields.value)
                else:
                    debug_lines.append("  vec_fields error: %s" % fields.error)
            inspect.notices.append("\n".join(debug_lines))

        # Read state
        try:
            state = read_fn(ctx, sym)
        except Exception as e:
            inspect.error = str(e)
            print(inspect.error)
            get_session().record(
                command=full_cmd,
                why=why_template,
                lldb_equiv=lldb_template.format(sym=sym) if lldb_template else "",
                error=inspect.error,
                location=location,
                source_context=source_context,
            )
            return

        if state is None:
            inspect.error = "could not interpret %s" % type_label
            print("%s: %s" % (sym, inspect.error))
            get_session().record(
                command=full_cmd,
                why=why_template,
                lldb_equiv=lldb_template.format(sym=sym) if lldb_template else "",
                error=inspect.error,
                location=location,
                source_context=source_context,
            )
            return

        # Success - build output
        inspect.state = state
        inspect.output = "%s: %s" % (sym, format_fn(state, flags['dump_mode']))

        # Add diff if requested
        if flags['show_diff'] and preview_fn:
            inspect.diff = compute_diff(type_label, sym, preview_fn)

        # Add watch notice if requested
        if flags['add_watch'] and watch_paths:
            wp_id = add_watchpoint(debugger, exe_ctx, type_label, sym, state, ctx)
            if wp_id:
                inspect.notices.append("watch: %s (wp #%d)" % (sym, wp_id))
            else:
                inspect.notices.append("watch: %s (already active or failed)" % sym)

        # Add display notice if requested
        if flags['add_display']:
            hook_id = add_display_hook(debugger, cmd_name, sym)
            if hook_id:
                inspect.notices.append("display: %s (hook #%d)" % (sym, hook_id))
            else:
                inspect.notices.append("display: %s (already active)" % sym)

        # Single output point
        print(inspect.full_output())

        # Single recording point - captures everything
        get_session().record(
            command=full_cmd,
            why=why_template,
            lldb_equiv=lldb_template.format(sym=sym) if lldb_template else "",
            output=inspect.full_output(),
            location=location,
            source_context=source_context,
        )

    # Auto-register command
    COMMANDS[cmd_name] = (command, "types")
    return command


# ============================================================================
# Generated Commands
# ============================================================================

# Vec (diff + watch)
rvec = make_type_command(
    read_vec_cached, format_vec_output, "rvec", "Vec",
    supports_diff=True, supports_watch=True, preview_fn=format_vec_preview,
)

# String (diff + watch)
rstring = make_type_command(
    read_string_cached, format_string_output, "rstring", "String",
    supports_diff=True, supports_watch=True, preview_fn=format_string_preview,
)

# &str
rstr = make_type_command(read_str, format_str_output, "rstr", "&str")

# &[T] slice
rslice = make_type_command(read_slice, format_slice_output, "rslice", "&[T]")

# Box<T>
rbox = make_type_command(read_box, format_box_output, "rbox", "Box")
