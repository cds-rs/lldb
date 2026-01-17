# lldb_rust/commands/trace.py
# Variable Lifecycle Instrumentation (rtrace)
#
# Uses Q query system for type navigation.

import argparse
import shlex
from dataclasses import dataclass, field
from typing import Optional, Dict, List, Tuple

import lldb

from ..registry import lldb_command
from ..query import Q
from ..memory import read_bytes
from ..types import get_rust_type_kind
from .trace_output import (
    generate_memory_dot,
    generate_timeline_dot,
    print_summary,
)


# ============================================================================
# Domain Types
# ============================================================================

@dataclass
class VarSnapshot:
    """Snapshot of a variable's state at a point in time."""
    name: str
    type_name: str
    type_kind: str
    stack_addr: int
    data_addr: int
    length: int
    capacity: int
    value_preview: str
    raw_bytes: bytes = field(default_factory=bytes, repr=False)


@dataclass
class StepState:
    """State captured at a single step."""
    step_num: int
    file: str
    line: int
    function: str
    variables: Dict[str, VarSnapshot]


@dataclass
class VarEvent:
    """A variable lifecycle event."""
    step_num: int
    event_type: str  # 'init', 'change', 'drop'
    var_name: str
    old_snapshot: Optional[VarSnapshot]
    new_snapshot: Optional[VarSnapshot]
    file: str
    line: int


# ============================================================================
# Snapshot Capture
# ============================================================================

def _get_value_preview(process, data_addr: int, length: int, type_kind: str, max_len: int = 50) -> str:
    """Get a preview of the value for display."""
    if length == 0 or data_addr == 0:
        return '""'

    try:
        preview_len = min(length, max_len)
        data = read_bytes(process, data_addr, preview_len)

        if type_kind in ('str_ref', 'string', 'box_str'):
            text = data.decode('utf-8', errors='replace')
            if length > max_len:
                text += "..."
            return '"%s"' % text
        elif type_kind in ('slice_u8', 'vec_u8', 'box_slice_u8'):
            hex_preview = ' '.join('%02x' % b for b in data[:16])
            if length > 16:
                hex_preview += " ..."
            return '[%s]' % hex_preview
        else:
            return '(%d bytes)' % length
    except Exception:
        return "(unreadable)"


def _extract_fields_q(q: Q, type_kind: str) -> Tuple[int, int, int]:
    """Extract (data_addr, length, capacity) using Q query system."""
    if type_kind in ('string', 'vec_u8'):
        fields = q.string_fields() if type_kind == 'string' else q.vec_fields()
        if fields.is_ok():
            return fields.value
    elif type_kind in ('str_ref', 'slice_u8', 'box_str', 'box_slice_u8'):
        fields = q.slice_fields()
        if fields.is_ok():
            ptr, length = fields.value
            return (ptr, length, 0)

    return (0, 0, 0)


def _capture_var_snapshot(var, process) -> Optional[VarSnapshot]:
    """Capture a snapshot of a single variable using Q."""
    q = Q(var)

    name = q.name()
    if not name or name.startswith('__'):
        return None

    stack_addr = q.address().unwrap_or(0)
    if stack_addr == 0 or stack_addr == lldb.LLDB_INVALID_ADDRESS:
        return None

    type_kind = get_rust_type_kind(var)
    type_name = q.type_name() or "(unknown)"

    data_addr, length, capacity = _extract_fields_q(q, type_kind)

    # Fallback for unknown types
    if data_addr == 0 and type_kind == 'unknown':
        data_addr = stack_addr
        length = q.byte_size()

    # Read raw bytes for comparison
    raw_bytes = b""
    if data_addr and length > 0:
        try:
            raw_bytes = read_bytes(process, data_addr, min(length, 64))
        except Exception:
            pass

    value_preview = _get_value_preview(process, data_addr, length, type_kind)

    return VarSnapshot(
        name=name,
        type_name=type_name,
        type_kind=type_kind,
        stack_addr=stack_addr,
        data_addr=data_addr,
        length=length,
        capacity=capacity,
        value_preview=value_preview,
        raw_bytes=raw_bytes,
    )


def _capture_frame_variables(frame, process) -> Dict[str, VarSnapshot]:
    """Capture all variables in the current frame."""
    variables = {}

    args = frame.GetVariables(True, False, False, False)
    locals_ = frame.GetVariables(False, True, False, False)

    for var_list in [args, locals_]:
        for i in range(var_list.GetSize()):
            var = var_list.GetValueAtIndex(i)
            snap = _capture_var_snapshot(var, process)
            if snap:
                variables[snap.name] = snap

    return variables


# ============================================================================
# Change Detection
# ============================================================================

def _detect_changes(prev_state: Optional[StepState],
                    curr_state: StepState,
                    next_state: Optional[StepState] = None) -> List[VarEvent]:
    """
    Compare two states to find variable changes.

    For 'init' events, we use next_state (if available) to get the actual
    initialized value, since variables are captured BEFORE the line executes.
    """
    events = []

    if prev_state is None:
        for name, snap in curr_state.variables.items():
            actual_snap = snap
            if next_state and name in next_state.variables:
                actual_snap = next_state.variables[name]
            events.append(VarEvent(
                step_num=curr_state.step_num,
                event_type='init',
                var_name=name,
                old_snapshot=None,
                new_snapshot=actual_snap,
                file=curr_state.file,
                line=curr_state.line,
            ))
        return events

    prev_vars = set(prev_state.variables.keys())
    curr_vars = set(curr_state.variables.keys())

    # New variables
    for name in curr_vars - prev_vars:
        snap = curr_state.variables[name]
        if next_state and name in next_state.variables:
            next_snap = next_state.variables[name]
            if next_snap.data_addr != 0 or next_snap.length > 0 or snap.data_addr == 0:
                snap = next_snap
        events.append(VarEvent(
            step_num=curr_state.step_num,
            event_type='init',
            var_name=name,
            old_snapshot=None,
            new_snapshot=snap,
            file=curr_state.file,
            line=curr_state.line,
        ))

    # Dropped variables
    for name in prev_vars - curr_vars:
        events.append(VarEvent(
            step_num=curr_state.step_num,
            event_type='drop',
            var_name=name,
            old_snapshot=prev_state.variables[name],
            new_snapshot=None,
            file=curr_state.file,
            line=curr_state.line,
        ))

    # Changed variables
    for name in prev_vars & curr_vars:
        old = prev_state.variables[name]
        new = curr_state.variables[name]
        if old.raw_bytes != new.raw_bytes or old.data_addr != new.data_addr or old.length != new.length:
            events.append(VarEvent(
                step_num=curr_state.step_num,
                event_type='change',
                var_name=name,
                old_snapshot=old,
                new_snapshot=new,
                file=curr_state.file,
                line=curr_state.line,
            ))

    return events


# ============================================================================
# Process Management
# ============================================================================

def _launch_process(target, verbose: bool) -> Optional[Tuple]:
    """
    Launch process and stop at main.

    Returns (process, thread) on success, None on failure.
    """
    import time

    process = target.GetProcess()

    # Kill existing exited process
    if process and process.IsValid() and process.GetState() == lldb.eStateExited:
        process.Kill()
        process = None

    # Launch if needed
    if not process or not process.IsValid():
        bp = target.BreakpointCreateByLocation("main.rs", 2)
        bp_type = "main.rs:2"
        if not bp.IsValid() or bp.GetNumLocations() == 0:
            bp = target.BreakpointCreateByName("main")
            bp_type = "main function"

        if not bp.IsValid():
            return None, "could not set breakpoint at main"

        if verbose:
            print("Set breakpoint at %s (%d locations)" % (bp_type, bp.GetNumLocations()))

        process = target.LaunchSimple(None, None, None)
        if not process or not process.IsValid():
            return None, "could not launch process"

        # Wait for stop
        for _ in range(20):
            state = process.GetState()
            if state == lldb.eStateStopped:
                break
            if state == lldb.eStateExited:
                return None, "process exited before stopping"
            time.sleep(0.05)

        if process.GetState() != lldb.eStateStopped:
            return None, "process did not stop (state=%d)" % process.GetState()

        target.DeleteAllBreakpoints()

    # Validate state
    if process.GetState() != lldb.eStateStopped:
        return None, "process is not stopped"

    thread = process.GetSelectedThread()
    if not thread or not thread.IsValid():
        return None, "no valid thread"

    return (process, thread), None


def _step_thread(thread, step_into: bool):
    """Execute one step (into or over)."""
    if step_into:
        thread.StepInto()
    else:
        thread.StepOver()


# ============================================================================
# Trace Collection
# ============================================================================

def _collect_trace_steps(process, thread, max_steps: int, step_into: bool,
                         verbose: bool) -> List[StepState]:
    """Collect variable snapshots at each step."""
    history = []
    step_num = 0

    while step_num < max_steps:
        state = process.GetState()

        if state == lldb.eStateExited:
            if verbose:
                print("[step %d] Process exited" % step_num)
            break

        if state != lldb.eStateStopped:
            if verbose:
                print("[step %d] Process not stopped (state=%d)" % (step_num, state))
            break

        frame = thread.GetFrameAtIndex(0)
        if not frame or not frame.IsValid():
            if verbose:
                print("[step %d] No valid frame" % step_num)
            break

        line_entry = frame.GetLineEntry()
        file_name = line_entry.GetFileSpec().GetFilename() or "(unknown)"
        line_num = line_entry.GetLine()

        # Skip frames without source info
        if line_num == 0:
            _step_thread(thread, step_into)
            step_num += 1
            continue

        variables = _capture_frame_variables(frame, process)

        history.append(StepState(
            step_num=step_num,
            file=file_name,
            line=line_num,
            function=frame.GetFunctionName() or "(unknown)",
            variables=variables,
        ))

        if verbose:
            print("[step %d] %s:%d - %d variables" % (step_num, file_name, line_num, len(variables)))

        _step_thread(thread, step_into)
        step_num += 1

    return history


def _build_events(history: List[StepState]) -> List[VarEvent]:
    """Detect variable lifecycle events from history with lookahead."""
    events = []
    for i, curr_state in enumerate(history):
        prev_state = history[i - 1] if i > 0 else None
        next_state = history[i + 1] if i + 1 < len(history) else None
        events.extend(_detect_changes(prev_state, curr_state, next_state))
    return events


# ============================================================================
# Main Implementation
# ============================================================================

def _rtrace_impl(debugger, command, exe_ctx, result, step_into: bool):
    """Main implementation for rtraceo/rtracei."""
    parser = argparse.ArgumentParser(prog='rtrace', add_help=False)
    parser.add_argument('--max-steps', type=int, default=1000)
    parser.add_argument('--output', type=str, default='/tmp/rtrace')
    parser.add_argument('--verbose', action='store_true')

    try:
        args = parser.parse_args(shlex.split(command))
    except SystemExit:
        result.PutCString("usage: rtraceo/rtracei [--max-steps N] [--output PREFIX] [--verbose]")
        return

    target = debugger.GetSelectedTarget()
    if not target or not target.IsValid():
        result.PutCString("error: no target selected")
        return

    # Phase 1: Ensure process is running and stopped
    launch_result, error = _launch_process(target, args.verbose)
    if error:
        result.PutCString("error: %s" % error)
        return
    process, thread = launch_result

    step_mode = 'into' if step_into else 'over'
    print("Starting trace (max %d steps, step_%s)...\n" % (args.max_steps, step_mode))

    # Phase 2: Collect variable snapshots
    history = _collect_trace_steps(process, thread, args.max_steps, step_into, args.verbose)

    # Phase 3: Detect lifecycle events
    events = _build_events(history)

    # Phase 4: Generate outputs
    generate_memory_dot(history, events, "%s-memory.dot" % args.output)
    generate_timeline_dot(history, events, "%s-timeline.dot" % args.output)
    print_summary(history, events, args.output)


# ============================================================================
# LLDB Command Entry Points
# ============================================================================

@lldb_command("rtraceo", category="trace")
def rtraceo(debugger, command, exe_ctx, result, internal_dict):
    """
    rtraceo [--max-steps N] [--output PREFIX] [--verbose]

    Trace variable lifecycle by stepping OVER function calls.
    Captures all variables at each step, detects changes, and generates DOT files.

    Options:
      --max-steps N     Maximum steps before stopping (default: 1000)
      --output PREFIX   Output file prefix (default: /tmp/rtrace)
                        Generates: PREFIX-memory.dot, PREFIX-timeline.dot
      --verbose         Show each step as it happens

    Example:
      (lldb) target create target/debug/myprogram
      (lldb) rtraceo --output /tmp/test --verbose
    """
    try:
        _rtrace_impl(debugger, command, exe_ctx, result, step_into=False)
    except Exception as e:
        import traceback
        result.PutCString("error: %s\n%s" % (e, traceback.format_exc()))


@lldb_command("rtracei", category="trace")
def rtracei(debugger, command, exe_ctx, result, internal_dict):
    """
    rtracei [--max-steps N] [--output PREFIX] [--verbose]

    Trace variable lifecycle by stepping INTO function calls.
    Captures all variables at each step, detects changes, and generates DOT files.

    Options:
      --max-steps N     Maximum steps before stopping (default: 1000)
      --output PREFIX   Output file prefix (default: /tmp/rtrace)
                        Generates: PREFIX-memory.dot, PREFIX-timeline.dot
      --verbose         Show each step as it happens

    Example:
      (lldb) target create target/debug/myprogram
      (lldb) rtracei --output /tmp/test --verbose
    """
    try:
        _rtrace_impl(debugger, command, exe_ctx, result, step_into=True)
    except Exception as e:
        import traceback
        result.PutCString("error: %s\n%s" % (e, traceback.format_exc()))
