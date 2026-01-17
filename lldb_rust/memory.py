# lldb_rust/memory.py
# Memory reading utilities for LLDB

import lldb


def read_u64(process, addr):
    """Read a u64 from process memory."""
    err = lldb.SBError()
    v = process.ReadUnsignedFromMemory(addr, 8, err)
    if err.Fail():
        raise RuntimeError("failed reading u64 @ 0x%x: %s" % (addr, err.GetCString()))
    return v


def read_bytes(process, addr, n):
    """Read n bytes from process memory."""
    err = lldb.SBError()
    b = process.ReadMemory(addr, n, err)
    if err.Fail():
        raise RuntimeError("failed reading %d bytes @ 0x%x: %s" % (n, addr, err.GetCString()))
    return b if isinstance(b, (bytes, bytearray)) else bytes(b)


def read_ptr(process, addr):
    """Read a pointer from process memory."""
    err = lldb.SBError()
    p = process.ReadPointerFromMemory(addr, err)
    if err.Fail():
        raise RuntimeError("failed reading ptr @ 0x%x: %s" % (addr, err.GetCString()))
    return p
