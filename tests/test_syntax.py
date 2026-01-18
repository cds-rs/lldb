"""Syntax validation tests for lldb_rust modules."""

import ast
from pathlib import Path

LLDB_DIR = Path(__file__).parent.parent


def test_all_python_files_have_valid_syntax():
    """Verify all .py files parse without syntax errors."""
    errors = []

    for py_file in LLDB_DIR.rglob("*.py"):
        # Skip test files and __pycache__
        if "__pycache__" in str(py_file):
            continue

        try:
            ast.parse(py_file.read_text())
        except SyntaxError as e:
            errors.append(f"{py_file.name}:{e.lineno}: {e.msg}")

    assert not errors, "Syntax errors found:\n" + "\n".join(errors)


def test_modules_importable():
    """Verify modules can be imported (catches missing dependencies, circular imports)."""
    import sys
    sys.path.insert(0, str(LLDB_DIR))

    # Mock lldb module since we're not running inside LLDB
    import types
    mock_lldb = types.ModuleType("lldb")
    mock_lldb.LLDB_INVALID_ADDRESS = 0xFFFFFFFFFFFFFFFF
    mock_lldb.SBError = type("SBError", (), {})
    mock_lldb.eStateInvalid = 0
    mock_lldb.eStateUnloaded = 1
    mock_lldb.eStateExited = 10
    mock_lldb.eStateDetached = 11
    mock_lldb.eStateStopped = 5
    sys.modules["lldb"] = mock_lldb

    # Now try importing
    import lldb_rust
    import lldb_rust.memory
    import lldb_rust.expressions
    import lldb_rust.types
    import lldb_rust.formatting
    import lldb_rust.context
    import lldb_rust.commands
    import lldb_rust.commands.memory
    import lldb_rust.commands.trace
    import lldb_rust.commands.explore
    import lldb_rust.hexarch
    import lldb_rust.command_spec


if __name__ == "__main__":
    test_all_python_files_have_valid_syntax()
    print("syntax ok")
    test_modules_importable()
    print("imports ok")
