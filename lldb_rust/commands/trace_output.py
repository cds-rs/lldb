# lldb_rust/commands/trace_output.py
# Trace output generation (DOT graphs and summary)
#
# Pure presentation layer - no LLDB dependency.

from pathlib import Path
from typing import Dict, List, Tuple, TYPE_CHECKING

if TYPE_CHECKING:
    from .trace import VarSnapshot, StepState, VarEvent


# ============================================================================
# Address Classification
# ============================================================================

def classify_address(addr: int) -> str:
    """Classify an address as 'stack', 'heap', or 'static'."""
    # Heuristic for arm64 macOS:
    # Stack: 0x16f000000000 - 0x170000000000
    # Heap: middle range (0x600000000 - 0x16f000000000)
    # Static/rodata: low (near 0x100000000)
    if addr == 0:
        return "null"
    if addr < 0x200000000:
        return "static"
    if addr >= 0x16f000000000:
        return "stack"
    return "heap"


# ============================================================================
# Source File Filtering
# ============================================================================

_SKIP_PATTERNS = frozenset([
    'rt.rs', 'backtrace.rs', 'function.rs', 'panic.rs',
    'alloc/', 'core/', 'std/', 'rustc/',
    '(unknown)', 'lang_start',
])


def is_user_source(filename: str) -> bool:
    """Check if a filename is user source code (not stdlib/runtime)."""
    if not filename:
        return False
    return not any(pattern in filename for pattern in _SKIP_PATTERNS)


# ============================================================================
# DOT Generation
# ============================================================================

def _escape_dot(s: str) -> str:
    """Escape a string for DOT format."""
    return (s.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')
            .replace('<', '\\<').replace('>', '\\>').replace('{', '\\{')
            .replace('}', '\\}').replace('|', '\\|'))


def generate_memory_dot(history: List['StepState'], events: List['VarEvent'], output_file: str):
    """Generate memory layout DOT file."""
    lines = [
        'digraph MemoryLayout {',
        '  rankdir=LR;',
        '  node [shape=record, fontname="Courier"];',
        '',
    ]

    # Collect final state from user code
    final_vars: Dict[str, 'VarSnapshot'] = {}
    for state in history:
        if is_user_source(state.file):
            final_vars.update(state.variables)

    if not final_vars:
        lines.extend(['  empty [label="No variables captured"];', '}'])
        Path(output_file).write_text('\n'.join(lines))
        return

    # Categorize by address region
    heap_addrs = {}
    static_addrs = {}

    for name, snap in final_vars.items():
        region = classify_address(snap.data_addr)
        if region == 'heap':
            heap_addrs[snap.data_addr] = (name, snap)
        elif region == 'static':
            static_addrs[snap.data_addr] = (name, snap)

    # Stack frame cluster
    lines.append('  subgraph cluster_stack {')
    lines.append('    label="Stack Frame";')
    lines.append('    style=filled; fillcolor="#f0f0f0";')

    stack_fields = [
        '<%s> %s\\n0x%x' % (name, _escape_dot(name), snap.stack_addr)
        for name, snap in final_vars.items()
    ]
    lines.append('    stack [label="%s"];' % ' | '.join(stack_fields))
    lines.append('  }')
    lines.append('')

    # Heap cluster
    if heap_addrs:
        lines.append('  subgraph cluster_heap {')
        lines.append('    label="Heap";')
        lines.append('    style=filled; fillcolor="#e0ffe0";')
        for addr, (name, snap) in heap_addrs.items():
            node_id = 'heap_%x' % addr
            escaped = _escape_dot(snap.value_preview)
            type_short = snap.type_kind.replace('_', ' ')
            if snap.capacity > 0:
                label = '{%s|0x%x|len=%d cap=%d|%s}' % (type_short, addr, snap.length, snap.capacity, escaped)
            else:
                label = '{%s|0x%x|len=%d|%s}' % (type_short, addr, snap.length, escaped)
            lines.append('    %s [label="%s"];' % (node_id, label))
        lines.append('  }')
        lines.append('')

    # Static cluster
    if static_addrs:
        lines.append('  subgraph cluster_static {')
        lines.append('    label="Static (.rodata)";')
        lines.append('    style=filled; fillcolor="#ffe0e0";')
        for addr, (name, snap) in static_addrs.items():
            node_id = 'static_%x' % addr
            escaped = _escape_dot(snap.value_preview)
            lines.append('    %s [label="{&str literal|0x%x|%s}"];' % (node_id, addr, escaped))
        lines.append('  }')
        lines.append('')

    # Pointer edges
    for name, snap in final_vars.items():
        if snap.data_addr == 0 or snap.data_addr == snap.stack_addr:
            continue
        region = classify_address(snap.data_addr)
        if region == 'heap':
            target = 'heap_%x' % snap.data_addr
            edge = 'owns' if snap.type_kind in ('string', 'box_str', 'vec_u8', 'box_slice_u8') else 'borrows'
            lines.append('  stack:%s -> %s [label="%s"];' % (name, target, edge))
        elif region == 'static':
            lines.append('  stack:%s -> static_%x [label="borrows"];' % (name, snap.data_addr))

    lines.append('}')
    Path(output_file).write_text('\n'.join(lines))


def generate_timeline_dot(history: List['StepState'], events: List['VarEvent'], output_file: str):
    """Generate timeline DOT file."""
    lines = [
        'digraph Timeline {',
        '  rankdir=TB;',
        '  node [shape=box, fontname="Courier"];',
        '',
    ]

    user_events = [e for e in events if is_user_source(e.file)]

    if not user_events:
        lines.extend(['  empty [label="No events captured"];', '}'])
        Path(output_file).write_text('\n'.join(lines))
        return

    line_nums = sorted(set(e.line for e in user_events))

    # Line nodes
    lines.append('  subgraph cluster_lines {')
    lines.append('    rank=same;')
    for ln in line_nums:
        lines.append('    L%d [label="L%d", shape=circle, width=0.3];' % (ln, ln))
    if len(line_nums) > 1:
        lines.append('    %s [style=dotted];' % ' -> '.join('L%d' % ln for ln in line_nums))
    lines.append('  }')
    lines.append('')

    # Event nodes
    for i, event in enumerate(user_events, 1):
        node_id = 'event_%d' % i

        if event.event_type == 'init':
            snap = event.new_snapshot
            escaped = _escape_dot(snap.value_preview)
            label = '%s\\ninit: %s\\n%s' % (event.var_name, snap.type_kind, escaped)
            color = 'green'
        elif event.event_type == 'drop':
            label = '%s\\ndropped' % event.var_name
            color = 'red'
        elif event.event_type == 'change':
            old_preview = _escape_dot(event.old_snapshot.value_preview)
            new_preview = _escape_dot(event.new_snapshot.value_preview)
            label = '%s\\nchanged\\n%s -> %s' % (event.var_name, old_preview, new_preview)
            color = 'orange'
        else:
            continue

        lines.append('  %s [label="%s", color=%s];' % (node_id, label, color))
        lines.append('  L%d -> %s;' % (event.line, node_id))

    lines.append('}')
    Path(output_file).write_text('\n'.join(lines))


# ============================================================================
# Summary Output
# ============================================================================

def print_summary(history: List['StepState'], events: List['VarEvent'], output_prefix: str):
    """Print summary of the trace."""
    print("\n=== Variable Lifecycle Summary ===\n")

    user_events = [e for e in events if is_user_source(e.file)]

    # Group by line
    events_by_line: Dict[Tuple[str, int], List['VarEvent']] = {}
    for event in user_events:
        key = (event.file, event.line)
        events_by_line.setdefault(key, []).append(event)

    for (file, line), line_events in sorted(events_by_line.items()):
        for event in line_events:
            if event.event_type == 'init':
                snap = event.new_snapshot
                region = classify_address(snap.data_addr)
                print("Line %d: %s initialized" % (line, event.var_name))
                if snap.capacity > 0:
                    print("  %s @ stack:0x%x -> %s:0x%x len=%d cap=%d"
                          % (snap.type_kind, snap.stack_addr, region, snap.data_addr, snap.length, snap.capacity))
                else:
                    print("  %s @ stack:0x%x -> %s:0x%x len=%d"
                          % (snap.type_kind, snap.stack_addr, region, snap.data_addr, snap.length))
                print("  value: %s\n" % snap.value_preview)
            elif event.event_type == 'change':
                print("Line %d: %s changed" % (line, event.var_name))
                print("  from: %s" % event.old_snapshot.value_preview)
                print("  to:   %s\n" % event.new_snapshot.value_preview)
            elif event.event_type == 'drop':
                print("Line %d: %s dropped\n" % (line, event.var_name))

    # Stats
    init_count = sum(1 for e in user_events if e.event_type == 'init')
    change_count = sum(1 for e in user_events if e.event_type == 'change')
    drop_count = sum(1 for e in user_events if e.event_type == 'drop')

    print("=== Stats ===")
    print("Total steps: %d" % len(history))
    print("Variables tracked: %d" % len(set(e.var_name for e in user_events)))
    print("Events: %d init, %d change, %d drop" % (init_count, change_count, drop_count))
    print()
    print("Memory DOT: %s-memory.dot" % output_prefix)
    print("Timeline DOT: %s-timeline.dot" % output_prefix)
