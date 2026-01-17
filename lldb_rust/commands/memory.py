# lldb_rust/commands/memory.py
# Low-level Memory Commands

from ..registry import lldb_command
from ..expressions import eval_as_u64
from ..context import require_frame


def _resolve_addr(frame, expr):
    """Resolve expression to address, auto-adding & for bare symbols."""
    # Don't add & to numeric literals or expressions with operators
    if expr.startswith(("0x", "0X")) or expr.isdigit():
        return eval_as_u64(frame, expr)
    if not any(ch in expr for ch in "&*()[]->.+-"):
        expr = "&" + expr
    return eval_as_u64(frame, expr)


def _mem_read(debugger, exe_ctx, result, expr, count, fmt, size):
    """Common memory read logic."""
    try:
        frame = require_frame(exe_ctx)
        addr = _resolve_addr(frame, expr)
        debugger.HandleCommand(
            "memory read -f %s -s %d -c %d 0x%x" % (fmt, size, count, addr)
        )
    except Exception as e:
        result.PutCString(str(e))


@lldb_command("mem", category="memory")
def mem(debugger, command, exe_ctx, result, internal_dict):
    """
    mem <expr> [count] [size]

    Dump memory at expression address (hex format).
      mem var        -> dumps &var (32 bytes, size=1)
      mem &var 64    -> dumps 64 bytes
      mem ptr 8 8    -> dumps 8 u64s
    """
    args = command.strip().split()
    if not args:
        result.PutCString("usage: mem <expr> [count] [size]")
        return

    expr = args[0]
    count = int(args[1], 0) if len(args) >= 2 else 32
    size = int(args[2], 0) if len(args) >= 3 else 1
    _mem_read(debugger, exe_ctx, result, expr, count, "x", size)


@lldb_command("memb", category="memory")
def memb(debugger, command, exe_ctx, result, internal_dict):
    """
    memb <expr> [count]

    Dump memory as bytes with ASCII sidebar.
    """
    args = command.strip().split()
    if not args:
        result.PutCString("usage: memb <expr> [count]")
        return

    expr = args[0]
    count = int(args[1], 0) if len(args) >= 2 else 64
    _mem_read(debugger, exe_ctx, result, expr, count, "Y", 1)


@lldb_command("memw", category="memory")
def memw(debugger, command, exe_ctx, result, internal_dict):
    """
    memw <expr> [count]

    Dump memory as u64 words (hex).
    """
    args = command.strip().split()
    if not args:
        result.PutCString("usage: memw <expr> [count]")
        return

    expr = args[0]
    count = int(args[1], 0) if len(args) >= 2 else 8
    _mem_read(debugger, exe_ctx, result, expr, count, "x", 8)


@lldb_command("memd", category="memory")
def memd(debugger, command, exe_ctx, result, internal_dict):
    """
    memd <expr> [count]

    Dump memory as u64 words (decimal).
    """
    args = command.strip().split()
    if not args:
        result.PutCString("usage: memd <expr> [count]")
        return

    expr = args[0]
    count = int(args[1], 0) if len(args) >= 2 else 8
    _mem_read(debugger, exe_ctx, result, expr, count, "u", 8)
