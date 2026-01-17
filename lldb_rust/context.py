# lldb_rust/context.py
# Context validation and pointer utilities

import lldb


def require_frame(exe_ctx):
    """Get frame from exe_ctx or raise."""
    frame = exe_ctx.frame
    if not frame or not frame.IsValid():
        raise RuntimeError("no valid frame")
    return frame


def require_process(exe_ctx):
    """Get process from exe_ctx or raise."""
    process = exe_ctx.process
    if not process or not process.IsValid():
        raise RuntimeError("no valid process")
    return process


def looks_like_ptr(x):
    """Heuristic: is this value likely a pointer? (arm64 macOS)

    Valid user-space addresses on arm64 macOS are typically < 0x200000000000
    """
    return 0x10000 < x < 0x200000000000


def get_value_address(val, frame, sym, eval_as_u64_func):
    """Get address of value, with fallback to expression evaluation.

    Args:
        val: SBValue from evaluating the symbol
        frame: Current frame for expression evaluation
        sym: Symbol name for fallback evaluation
        eval_as_u64_func: Function to evaluate "&sym" as u64 (to avoid circular imports)

    Returns:
        Address as integer
    """
    addr = val.GetLoadAddress()
    if addr == 0 or addr == lldb.LLDB_INVALID_ADDRESS:
        addr = eval_as_u64_func(frame, "&" + sym)
    return addr
