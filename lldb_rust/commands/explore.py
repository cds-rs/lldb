# lldb_rust/commands/explore.py
"""Exploration commands for testing the query system.

Commands:
  rexplore <sym>     - Explore a value's structure via LLDB's type system
  rquery <sym>       - Test the Q query system on a value
"""

import lldb
from ..registry import lldb_command
from ..query import Q


@lldb_command("rexplore", category="debug")
def rexplore(debugger, command, exe_ctx, result, internal_dict):
    """
    rexplore <symbol>

    Explore a value's structure via LLDB's type system.
    Shows type info, template args, children, and common paths.
    """
    sym = command.strip()
    if not sym:
        result.PutCString("usage: rexplore <symbol>")
        return

    frame = exe_ctx.frame
    if not frame or not frame.IsValid():
        result.PutCString("error: no valid frame")
        return

    val = frame.EvaluateExpression(sym)
    if not val or not val.IsValid():
        result.PutCString(f"error: could not evaluate '{sym}'")
        return

    lines = []
    lines.append(f"{'='*60}")
    lines.append(f"Exploring: {sym}")
    lines.append(f"{'='*60}")

    # Basic info
    lines.append(f"\n--- Value Info ---")
    lines.append(f"Name:        {val.GetName()}")
    lines.append(f"Value:       {val.GetValue()}")
    lines.append(f"Summary:     {val.GetSummary()}")
    lines.append(f"ByteSize:    {val.GetByteSize()}")
    lines.append(f"LoadAddress: 0x{val.GetLoadAddress():x}")
    lines.append(f"NumChildren: {val.GetNumChildren()}")

    # Type info
    t = val.GetType()
    lines.append(f"\n--- Type Info ---")
    lines.append(f"TypeName:      {val.GetTypeName()}")
    lines.append(f"Type.Name:     {t.GetName()}")
    lines.append(f"CanonicalType: {t.GetCanonicalType().GetName()}")
    lines.append(f"IsPointer:     {t.IsPointerType()}")
    lines.append(f"IsReference:   {t.IsReferenceType()}")

    pointee = t.GetPointeeType()
    if pointee and pointee.IsValid():
        lines.append(f"PointeeType:   {pointee.GetName()} (size={pointee.GetByteSize()})")

    # Template arguments
    num_template_args = t.GetNumberOfTemplateArguments()
    lines.append(f"\n--- Template Arguments ({num_template_args}) ---")
    for i in range(num_template_args):
        arg_type = t.GetTemplateArgumentType(i)
        arg_kind = t.GetTemplateArgumentKind(i)
        if arg_type.IsValid():
            lines.append(f"  [{i}] {arg_type.GetName()} (kind={arg_kind}, size={arg_type.GetByteSize()})")
        else:
            lines.append(f"  [{i}] (invalid, kind={arg_kind})")

    # Fields
    num_fields = t.GetNumberOfFields()
    lines.append(f"\n--- Fields ({num_fields}) ---")
    for i in range(min(num_fields, 10)):
        field = t.GetFieldAtIndex(i)
        field_type = field.GetType()
        lines.append(f"  {field.GetName()}: {field_type.GetName()} (offset={field.GetOffsetInBytes()})")
    if num_fields > 10:
        lines.append(f"  ... ({num_fields - 10} more)")

    # Children
    num_children = val.GetNumChildren()
    lines.append(f"\n--- Children ({num_children}) ---")
    for i in range(min(num_children, 10)):
        child = val.GetChildAtIndex(i)
        if child and child.IsValid():
            child_val = child.GetValue() or ""
            lines.append(f"  [{i}] {child.GetName()}: {child.GetTypeName()} = {child_val}")
    if num_children > 10:
        lines.append(f"  ... ({num_children - 10} more)")

    # Try common paths
    lines.append(f"\n--- Common Paths ---")
    paths = [
        ".0",
        ".0.pointer",
        ".0.pointer.pointer",
        ".pointer",
        ".pointer.pointer",
        ".buf",
        ".buf.ptr",
        ".buf.ptr.pointer",
        ".vec",
        ".len",
        ".cap",
        ".__0",
        ".1",
    ]
    for path in paths:
        child = val.GetValueForExpressionPath(path)
        if child and child.IsValid():
            addr = child.GetLoadAddress()
            val_str = child.GetValue() or ""
            if addr != lldb.LLDB_INVALID_ADDRESS:
                lines.append(f"  {path}: {child.GetTypeName()} @ 0x{addr:x} = {val_str}")
            else:
                lines.append(f"  {path}: {child.GetTypeName()} = {val_str}")

    print("\n".join(lines))


@lldb_command("rquery", category="debug")
def rquery(debugger, command, exe_ctx, result, internal_dict):
    """
    rquery <symbol>

    Test the Q query system on a value.
    Shows what the query system can extract.
    """
    sym = command.strip()
    if not sym:
        result.PutCString("usage: rquery <symbol>")
        return

    frame = exe_ctx.frame
    if not frame or not frame.IsValid():
        result.PutCString("error: no valid frame")
        return

    q = Q.from_frame(frame, sym)

    lines = []
    lines.append(f"{'='*60}")
    lines.append(f"Query: {sym}")
    lines.append(f"{'='*60}")

    lines.append(f"\n--- Q State ---")
    lines.append(f"is_valid:    {q.is_valid()}")
    lines.append(f"is_err:      {q.is_err()}")
    if q._error:
        lines.append(f"error:       {q._error}")

    if q.is_valid():
        lines.append(f"\n--- Type Detection ---")
        lines.append(f"type_name:       {q.type_name()}")
        lines.append(f"canonical_type:  {q.canonical_type()}")
        lines.append(f"inner_type_name: {q.inner_type_name()}")
        lines.append(f"template_arg(0): {q.template_arg(0)}")
        lines.append(f"template_arg(1): {q.template_arg(1)}")
        lines.append(f"is_pointer:      {q.is_pointer()}")
        lines.append(f"pointee_type:    {q.pointee_type()}")
        lines.append(f"byte_size:       {q.byte_size()}")
        lines.append(f"num_children:    {q.num_children()}")

        lines.append(f"\n--- Value Extraction ---")
        lines.append(f"address:   {q.address()}")
        lines.append(f"unsigned:  {q.unsigned()}")

        lines.append(f"\n--- Navigation Tests ---")

        # Test Box paths
        lines.append(f"\n  Box paths:")
        box_paths = [".0.pointer.pointer", ".0.pointer", ".pointer.pointer", ".pointer"]
        for path in box_paths:
            nav = q.nav(path)
            if nav.is_valid():
                lines.append(f"    {path}: {nav.type_name()} = {nav.unsigned()}")
            else:
                lines.append(f"    {path}: (not found)")

        # Test nav_any
        box_ptr = q.nav_any(box_paths)
        lines.append(f"\n  nav_any(box_paths): {box_ptr}")

        # Test unwrap_box
        unwrapped = q.unwrap_box()
        lines.append(f"  unwrap_box(): {unwrapped}")

        # Test Vec paths
        lines.append(f"\n  Vec paths:")
        vec_paths = [".buf.ptr.pointer.pointer", ".buf.ptr.pointer", ".len", ".buf.cap"]
        for path in vec_paths:
            nav = q.nav(path)
            if nav.is_valid():
                lines.append(f"    {path}: {nav.type_name()} = {nav.unsigned()}")
            else:
                lines.append(f"    {path}: (not found)")

    print("\n".join(lines))


@lldb_command("rbox_smart", category="debug")
def rbox_smart(debugger, command, exe_ctx, result, internal_dict):
    """
    rbox_smart <symbol>

    Read Box<T> using the query system with smart type detection.
    """
    from ..core.box_reader import read_box_q, detect_inner_type, format_box_smart
    from ..adapters import LLDBContext

    sym = command.strip()
    if not sym:
        result.PutCString("usage: rbox_smart <symbol>")
        return

    frame = exe_ctx.frame
    if not frame or not frame.IsValid():
        result.PutCString("error: no valid frame")
        return

    q = Q.from_frame(frame, sym)
    ctx = LLDBContext(exe_ctx)

    if q.is_err():
        result.PutCString(f"error: {q._error}")
        return

    # Detect inner type
    inner = detect_inner_type(q)
    print(f"--- Detected Inner Type ---")
    print(f"  name:         {inner.name}")
    print(f"  is_sized:     {inner.is_sized}")
    print(f"  is_primitive: {inner.is_primitive}")
    print(f"  is_string:    {inner.is_string}")
    print(f"  is_slice:     {inner.is_slice}")
    print(f"  is_dyn:       {inner.is_dyn}")
    print(f"  elem_type:    {inner.elem_type}")
    print(f"  byte_size:    {inner.byte_size}")

    # Read the box
    state = read_box_q(q, ctx)
    if state is None:
        result.PutCString(f"error: could not read Box")
        return

    print(f"\n--- BoxState ---")
    print(f"  ptr:        0x{state.ptr:x}")
    print(f"  len:        {state.len}")
    print(f"  is_fat:     {state.is_fat}")
    print(f"  inner_type: {state.inner_type}")
    print(f"  data:       {state.data[:64]}...")

    print(f"\n--- Formatted ---")
    print(format_box_smart(state, inner))
