# lldb_rust/explore_types.py
"""Exploration script to understand LLDB's type introspection capabilities.

Run inside LLDB at a breakpoint with a Box variable:
  script exec(open('/Users/amal/.lldb/lldb_rust/explore_types.py').read())
  explore_box(lldb.frame, 'my_box_var')
"""

import lldb


def explore_value(val, indent=0):
    """Recursively explore an SBValue's structure."""
    prefix = "  " * indent

    print(f"{prefix}Name: {val.GetName()}")
    print(f"{prefix}Type: {val.GetTypeName()}")
    print(f"{prefix}Value: {val.GetValue()}")
    print(f"{prefix}Summary: {val.GetSummary()}")
    print(f"{prefix}NumChildren: {val.GetNumChildren()}")
    print(f"{prefix}ByteSize: {val.GetByteSize()}")
    print(f"{prefix}LoadAddress: 0x{val.GetLoadAddress():x}")

    # Explore type
    t = val.GetType()
    print(f"{prefix}Type.Name: {t.GetName()}")
    print(f"{prefix}Type.CanonicalType: {t.GetCanonicalType().GetName()}")
    print(f"{prefix}Type.IsPointerType: {t.IsPointerType()}")
    print(f"{prefix}Type.IsReferenceType: {t.IsReferenceType()}")
    print(f"{prefix}Type.PointeeType: {t.GetPointeeType().GetName() if t.GetPointeeType().IsValid() else 'N/A'}")
    print(f"{prefix}Type.NumFields: {t.GetNumberOfFields()}")
    print(f"{prefix}Type.NumTemplateArgs: {t.GetNumberOfTemplateArguments()}")

    # Template arguments (useful for generic types)
    for i in range(t.GetNumberOfTemplateArguments()):
        arg_type = t.GetTemplateArgumentType(i)
        arg_kind = t.GetTemplateArgumentKind(i)
        print(f"{prefix}  TemplateArg[{i}]: {arg_type.GetName()} (kind={arg_kind})")

    # Fields
    for i in range(t.GetNumberOfFields()):
        field = t.GetFieldAtIndex(i)
        print(f"{prefix}  Field[{i}]: {field.GetName()} : {field.GetType().GetName()}")


def explore_children(val, max_depth=3, indent=0):
    """Explore children recursively."""
    if indent >= max_depth:
        return

    prefix = "  " * indent
    print(f"{prefix}--- {val.GetName()} ({val.GetTypeName()}) ---")

    for i in range(val.GetNumChildren()):
        child = val.GetChildAtIndex(i)
        if child and child.IsValid():
            print(f"{prefix}Child[{i}]: {child.GetName()} = {child.GetValue()} ({child.GetTypeName()})")
            if child.GetNumChildren() > 0 and indent < max_depth - 1:
                explore_children(child, max_depth, indent + 1)


def explore_box(frame, sym):
    """Explore a Box<T> variable."""
    val = frame.EvaluateExpression(sym)
    if not val.IsValid():
        print(f"Could not evaluate {sym}")
        return

    print("=" * 60)
    print(f"Exploring: {sym}")
    print("=" * 60)

    explore_value(val)
    print()
    print("--- Children ---")
    explore_children(val, max_depth=4)

    # Try to dereference if it looks like a pointer
    t = val.GetType()
    if t.IsPointerType():
        print("\n--- Dereferenced ---")
        deref = val.Dereference()
        if deref and deref.IsValid():
            explore_value(deref)

    # Try common Rust Box paths
    print("\n--- Trying common paths ---")
    paths = [
        ".0",
        ".0.pointer",
        ".0.pointer.pointer",
        ".pointer",
        ".pointer.pointer",
        ".inner",
        ".__0",
    ]
    for path in paths:
        child = val.GetValueForExpressionPath(path)
        if child and child.IsValid():
            print(f"  {path}: {child.GetValue()} ({child.GetTypeName()})")


def explore_all_locals(frame):
    """Explore all local variables."""
    variables = frame.GetVariables(True, True, True, True)
    for var in variables:
        print(f"\n{'='*40}")
        print(f"Local: {var.GetName()}")
        explore_value(var, indent=1)


# When run interactively, this can be called like:
# explore_box(lldb.frame, 'my_box')
