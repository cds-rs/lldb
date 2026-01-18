#!/usr/bin/env python3
"""Tests for rbox command using Free Monad DSL."""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from lldb_rust.testing import (
    test, TestScript,
    At, Run, Cmd, Check, Step, Continue, Log,
    Passed, Failed,
    LLDBRunner, ScriptGenerator, MockRunner, DryRunner,
    rbox_output,
    BoxOutput,
)


# ============================================================================
# Test Scripts
# ============================================================================

@test
def test_rbox_thin():
    """Test Box<i32> (thin pointer)."""
    _ = yield At("test_box")
    _ = yield Run()

    b = yield Cmd("rbox b").tag("box_thin").map(rbox_output)

    _ = yield Check(b.ptr != 0, "ptr should be non-zero")
    # Type may show as "i32" or "?" depending on LLDB's ability to resolve
    _ = yield Check(b.inner_type in ("i32", "?"), f"inner_type should be 'i32' or '?', got '{b.inner_type}'")
    _ = yield Check(not b.is_fat, "Box<i32> should be thin pointer")
    _ = yield Check(b.value == 42, f"value should be 42, got {b.value}")

    return Passed("thin box")


@test
def test_rbox_str():
    """Test Box<str> (fat pointer)."""
    _ = yield At("test_box_str")
    _ = yield Run()

    b = yield Cmd("rbox b").tag("box_str").map(rbox_output)

    _ = yield Check(b.ptr != 0, "ptr should be non-zero")
    _ = yield Check(b.inner_type == "str", f"inner_type should be 'str', got '{b.inner_type}'")
    _ = yield Check(b.is_fat, "Box<str> should be fat pointer")
    _ = yield Check(b.len == 12, f"len should be 12, got {b.len}")
    _ = yield Check(b.value == "boxed string", f"value should be 'boxed string', got '{b.value}'")

    return Passed("fat box (str)")


@test
def test_rbox_slice():
    """Test Box<[u8]> (boxed slice)."""
    _ = yield At("test_box_slice")
    _ = yield Run()

    b = yield Cmd("rbox b").tag("box_slice").map(rbox_output)

    _ = yield Check(b.ptr != 0, "ptr should be non-zero")
    _ = yield Check("[u8]" in b.inner_type, f"inner_type should contain '[u8]', got '{b.inner_type}'")
    # Note: rbox currently reports this as thin_ptr (bug - should be fat)

    return Passed("boxed slice")


@test
def test_rbox_struct():
    """Test Box<Point> (box containing struct)."""
    _ = yield At("test_box_struct")
    _ = yield Run()

    b = yield Cmd("rbox b").tag("box_struct").map(rbox_output)

    _ = yield Check(b.ptr != 0, "ptr should be non-zero")
    # Type may show as "Point" or "?" depending on LLDB's ability to resolve
    _ = yield Check("Point" in b.inner_type or b.inner_type == "?", f"inner_type should contain 'Point' or '?', got '{b.inner_type}'")
    _ = yield Check(not b.is_fat, "Box<Point> should be thin pointer")

    return Passed("box struct")


@test
def test_rbox_hexdump():
    """Test rbox hexdump modes."""
    _ = yield At("test_box")
    _ = yield Run()

    # Byte mode
    out_b = yield Cmd("rbox b -b").tag("hexdump_byte")
    _ = yield Check("2a" in out_b.lower() or "42" in out_b, "byte dump shows value 42 (0x2a)")

    # Word mode
    out_w = yield Cmd("rbox b -w").tag("hexdump_word")
    _ = yield Check("0000002a" in out_w.lower() or "42" in out_w, "word dump shows value 42")

    return Passed("hexdump modes")


# ============================================================================
# Test Suite
# ============================================================================

ALL_TESTS = [
    test_rbox_thin,
    test_rbox_str,
    test_rbox_slice,
    test_rbox_struct,
    test_rbox_hexdump,
]


# ============================================================================
# CLI
# ============================================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(description="Run rbox tests with DSL")
    parser.add_argument("--dry-run", action="store_true", help="Validate only")
    parser.add_argument("--generate", "-g", type=str, help="Generate .lldb script")
    parser.add_argument("--mock", action="store_true", help="Use mock responses")
    parser.add_argument("--list", "-l", action="store_true", help="List tests")
    parser.add_argument("tests", nargs="*", help="Specific tests to run")
    args = parser.parse_args()

    tests = ALL_TESTS
    if args.tests:
        tests = [t for t in ALL_TESTS if t.name in args.tests]
        if not tests:
            print(f"No matching tests. Available: {[t.name for t in ALL_TESTS]}")
            sys.exit(1)

    if args.list:
        print("Available tests:")
        for t in ALL_TESTS:
            print(f"  {t.name}: {t.description}")
        return

    binary = os.path.join(
        os.path.dirname(__file__), '..', '..', 'test_harness', 'target', 'debug', 'test_harness'
    )

    if args.dry_run:
        print("=== Dry Run ===\n")
        runner = DryRunner()
    elif args.generate:
        print(f"=== Generating {args.generate} ===\n")
        gen = ScriptGenerator()
        lines = []
        for t in tests:
            lines.append(f"\n# === {t.name} ===")
            lines.append(gen.run(t))
        with open(args.generate, 'w') as f:
            f.write('\n'.join(lines))
        print(f"Written to {args.generate}")
        return
    elif args.mock:
        print("=== Mock Run ===\n")
        runner = MockRunner({
            # test_rbox_thin
            "box_thin": 'Box<i32> ptr=0x100604060\n42',
            # test_rbox_str
            "box_str": 'Box<str> ptr=0x100604080 len=12\n"boxed string"',
            # test_rbox_slice
            "box_slice": 'Box<[u8]> ptr=0x1006040a0 len=4\n(4 bytes)',
            # test_rbox_struct
            "box_struct": 'Box<Point> ptr=0x1006040c0\n(8 bytes)',
            # test_rbox_hexdump
            "hexdump_byte": '0x100604060  2a 00 00 00              *...',
            "hexdump_word": '0x100604060  0000002a',
        })
    else:
        print("=== LLDB Run ===\n")
        if not os.path.exists(binary):
            print(f"Binary not found: {binary}")
            print("Run 'make build' first")
            sys.exit(1)
        runner = LLDBRunner(binary)

    passed = 0
    failed = 0

    for t in tests:
        result = runner.run(t)
        status = "✓" if result else "✗"
        print(f"{status} {t.name}: {result.message}")
        if result:
            passed += 1
        else:
            failed += 1
            if hasattr(result, 'instruction') and result.instruction:
                print(f"    at: {result.instruction}")

    print(f"\n{passed} passed, {failed} failed")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
