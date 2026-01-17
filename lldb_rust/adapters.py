# lldb_rust/adapters.py
"""LLDB adapters implementing the port protocols.

These classes wrap LLDB primitives (SBValue, SBProcess, etc.) to implement
the abstract Value, DebugContext, and CommandExecutor protocols.
"""

from typing import Optional, Tuple, List

import lldb

from .result import Result
from .ports import Value, DebugContext, CommandResult, CommandExecutor


# ============================================================================
# LLDB-dependent Project Helpers
# ============================================================================

def get_binary_path(debugger) -> Optional[str]:
    """Get path to the binary being debugged."""
    target = debugger.GetSelectedTarget()
    if not target or not target.IsValid():
        return None
    exe = target.GetExecutable()
    if not exe or not exe.IsValid():
        return None
    return exe.GetDirectory() + '/' + exe.GetFilename()


def get_relative_binary_path(debugger, project_root: str) -> Optional[str]:
    """Get binary path relative to project root."""
    import os
    binary = get_binary_path(debugger)
    if not binary:
        return None
    try:
        return os.path.relpath(binary, project_root)
    except ValueError:
        return binary


def capture_breakpoints(debugger) -> List[str]:
    """Capture current breakpoints as setup commands."""
    target = debugger.GetSelectedTarget()
    if not target or not target.IsValid():
        return []

    commands = []
    for i in range(target.GetNumBreakpoints()):
        bp = target.GetBreakpointAtIndex(i)
        if not bp.IsValid():
            continue

        # Get first location's info
        if bp.GetNumLocations() > 0:
            loc = bp.GetLocationAtIndex(0)
            addr = loc.GetAddress()
            line_entry = addr.GetLineEntry()

            if line_entry.IsValid():
                # File:line breakpoint
                file_spec = line_entry.GetFileSpec()
                filename = file_spec.GetFilename()
                line = line_entry.GetLine()
                commands.append("breakpoint set --file %s --line %d" % (filename, line))
            else:
                # Function breakpoint
                func = addr.GetFunction()
                if func.IsValid():
                    commands.append("breakpoint set --name %s" % func.GetName())

    return commands


# ============================================================================
# LLDBValue Adapter
# ============================================================================

class LLDBValue(Value):
    """Adapter: wraps LLDB SBValue."""

    def __init__(self, sbvalue):
        self._v = sbvalue

    @property
    def raw(self):
        """Access underlying SBValue when needed."""
        return self._v

    def type_name(self) -> str:
        return self._v.GetTypeName() or ""

    def address(self) -> int:
        addr = self._v.GetLoadAddress()
        if addr == lldb.LLDB_INVALID_ADDRESS:
            return 0
        return addr

    def byte_size(self) -> int:
        return self._v.GetByteSize()

    def child_at_path(self, path: str) -> Optional['LLDBValue']:
        child = self._v.GetValueForExpressionPath(path)
        if child and child.IsValid():
            return LLDBValue(child)
        return None

    def child_value(self, name: str) -> Optional[int]:
        child = self._v.GetChildMemberWithName(name)
        if child and child.IsValid():
            return child.GetValueAsUnsigned()
        return None

    def get_vec_fields(self) -> Optional[Tuple[int, int, int]]:
        """Extract Vec fields using existing types.py implementation."""
        from .types import get_vec_fields_from_type
        return get_vec_fields_from_type(self._v)

    def get_string_fields(self) -> Optional[Tuple[int, int, int]]:
        """Extract String fields using existing types.py implementation."""
        from .types import get_string_fields_from_type
        return get_string_fields_from_type(self._v)

    def get_slice_fields(self) -> Optional[Tuple[int, int]]:
        """Extract slice/&str fields using existing types.py implementation."""
        from .types import get_slice_fields_from_type
        return get_slice_fields_from_type(self._v)


# ============================================================================
# LLDBContext Adapter
# ============================================================================

class LLDBContext(DebugContext):
    """Adapter: wraps LLDB execution context."""

    def __init__(self, exe_ctx):
        self._frame = exe_ctx.frame
        self._process = exe_ctx.process

    def eval(self, expr: str) -> LLDBValue:
        val = self._frame.EvaluateExpression(expr)
        return LLDBValue(val)

    def read_bytes(self, addr: int, size: int) -> bytes:
        if size <= 0:
            return b""
        error = lldb.SBError()
        data = self._process.ReadMemory(addr, size, error)
        if error.Fail():
            raise RuntimeError("read_bytes failed at 0x%x: %s" % (addr, error.GetCString()))
        return bytes(data)

    def read_u64(self, addr: int) -> int:
        import struct
        data = self.read_bytes(addr, 8)
        return struct.unpack('<Q', data)[0]

    def read_ptr(self, addr: int) -> int:
        return self.read_u64(addr)

    def address_of(self, expr: str) -> int:
        val = self._frame.EvaluateExpression("&" + expr)
        return val.GetValueAsUnsigned()

    def looks_like_ptr(self, addr: int) -> bool:
        # Heuristic for arm64 macOS
        if addr == 0:
            return False
        if addr < 0x1000:
            return False
        if addr > 0x0000_ffff_ffff_ffff:
            return False
        return True


# ============================================================================
# LLDBCommandExecutor Adapter
# ============================================================================

class LLDBCommandExecutor(CommandExecutor):
    """Adapter: executes commands via LLDB, routing to appropriate method."""

    def __init__(self, debugger):
        # Use global debugger if available (has correct execution context)
        if hasattr(lldb, 'debugger') and lldb.debugger:
            self._debugger = lldb.debugger
        else:
            self._debugger = debugger
        self._interpreter = self._debugger.GetCommandInterpreter()

    def _get_thread(self):
        """Get current thread if process is valid."""
        target = self._debugger.GetSelectedTarget()
        if not target or not target.IsValid():
            return None
        process = target.GetProcess()
        if not process or not process.IsValid():
            return None
        thread = process.GetSelectedThread()
        if not thread or not thread.IsValid():
            return None
        return thread

    def _get_process(self):
        """Get current process if valid."""
        target = self._debugger.GetSelectedTarget()
        if not target or not target.IsValid():
            return None
        process = target.GetProcess()
        if not process or not process.IsValid():
            return None
        return process

    def get_location(self) -> Optional[str]:
        """Get current source location (file:line)."""
        thread = self._get_thread()
        if not thread:
            return None
        frame = thread.GetSelectedFrame()
        if not frame or not frame.IsValid():
            return None
        line_entry = frame.GetLineEntry()
        if not line_entry.IsValid():
            return None
        return "%s:%d" % (line_entry.GetFileSpec().GetFilename(), line_entry.GetLine())

    def execute(self, cmd: str) -> 'Result[CommandResult]':
        """Execute command, routing to Python API or interpreter as needed."""
        cmd_base = cmd.split()[0] if cmd.split() else ""

        # Process control commands use Python API directly
        if cmd_base in self.PROCESS_CONTROL:
            return self._execute_process_control(cmd_base)

        # Everything else uses interpreter
        return self._execute_interpreter(cmd)

    def _execute_process_control(self, cmd_base: str) -> 'Result[CommandResult]':
        """Execute process control command via Python API."""
        thread = self._get_thread()
        if not thread:
            return Result.err("No valid thread for process control", cmd=cmd_base)

        action = self.PROCESS_CONTROL[cmd_base]

        # Dispatch table for thread operations
        thread_ops = {
            'step_over': lambda: thread.StepOver(),
            'step_into': lambda: thread.StepInto(),
            'step_over_inst': lambda: thread.StepInstruction(True),
            'step_into_inst': lambda: thread.StepInstruction(False),
            'step_out': lambda: thread.StepOut(),
        }

        try:
            if action in thread_ops:
                thread_ops[action]()
            elif action == 'continue':
                process = self._get_process()
                if not process:
                    return Result.err("No valid process for continue", cmd=cmd_base)
                process.Continue()

            return Result.ok(CommandResult(output="", location=self.get_location()))
        except Exception as e:
            return Result.err(str(e), cmd=cmd_base)

    def _execute_interpreter(self, cmd: str) -> 'Result[CommandResult]':
        """Execute command via LLDB interpreter."""
        ret = lldb.SBCommandReturnObject()
        # Don't use SetImmediateOutputFile - it causes async output to bleed
        # through in REPL contexts. Instead, capture and return output.

        self._interpreter.HandleCommand(cmd, ret)

        output = ret.GetOutput() or ""
        error = ret.GetError() or None

        if error:
            return Result.ok(CommandResult(output=output, error=error))
        return Result.ok(CommandResult(output=output))
