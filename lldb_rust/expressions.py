# lldb_rust/expressions.py
# Expression evaluation utilities for LLDB

import lldb


def eval_as_u64(frame, expr):
    """Evaluate expression and return as unsigned integer."""
    val = frame.EvaluateExpression(expr)
    if not val.IsValid():
        raise RuntimeError("invalid expression: %s" % expr)
    err = lldb.SBError()
    n = val.GetValueAsUnsigned(err)
    if err.Fail():
        raise RuntimeError("could not convert to unsigned: %s" % expr)
    return n


def eval_expr(frame, expr):
    """Evaluate expression and return SBValue."""
    val = frame.EvaluateExpression(expr)
    if not val or not val.IsValid():
        raise RuntimeError("invalid expression: %s" % expr)
    return val
