#!/usr/bin/env python3
"""Tests for rslice command using Free Monad DSL."""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from lldb_rust.testing import (
    test, TestScript,
    At, Run, Cmd, Check, Step, Continue, Log,
    Passed, Failed,
    LLDBRunner, ScriptGenerator, MockRunner, DryRunner,
    rslice_output, memory_read,
    SliceOutput, MemoryOutput,
    wrap, wrap_memory_as_slice,
)


# ============================================================================
# Test Scripts
# ============================================================================

@test
def test_rslice_basic():
    """Test basic rslice output parsing."""
    _ = yield At("test_slice")
    _ = yield Run()

    s = yield Cmd("rslice s").tag("rslice_basic").map(rslice_output)

    _ = yield Check(s.ptr != 0, "ptr should be non-zero")
    _ = yield Check(s.len == 3, f"len should be 3, got {s.len}")
    _ = yield Check(s.elem_type == "u32", f"elem_type should be 'u32', got '{s.elem_type}'")
    _ = yield Check(s.elements == [2, 3, 4], f"elements should be [2, 3, 4], got {s.elements}")

    return Passed("rslice basic")


@test
def test_rslice_fat_pointer():
    """Test &[T] is a fat pointer (ptr + len)."""
    _ = yield At("test_slice")
    _ = yield Run()

    # &[T] is 16 bytes on 64-bit: 8 for ptr, 8 for len
    mem = yield Cmd("memory read -count 2 -format x -size 8 &s").tag("fatptr_mem").map(memory_read)
    s = yield Cmd("rslice s").tag("fatptr_slice").map(rslice_output)

    # First or second 8 bytes should be the pointer
    _ = yield Check(
        s.ptr in mem,
        f"ptr {hex(s.ptr)} should be in fat pointer layout"
    )

    return Passed("fat pointer layout")


@test
def test_rslice_hexdump():
    """Test rslice hexdump modes."""
    _ = yield At("test_slice")
    _ = yield Run()

    # Byte mode - should show bytes
    out_b = yield Cmd("rslice s -b").tag("hexdump_byte")
    _ = yield Check("02" in out_b or "2" in out_b, "byte dump shows element 2")

    # Word mode (4 bytes for u32)
    out_w = yield Cmd("rslice s -w").tag("hexdump_word")
    _ = yield Check("00000002" in out_w or "2" in out_w, "word dump shows element 2")

    return Passed("hexdump modes")


@test
def test_rslice_subslice():
    """Test slice from a vector (middle elements)."""
    _ = yield At("test_slice")
    _ = yield Run()

    s = yield Cmd("rslice s").tag("subslice").map(rslice_output)

    # Slice is &numbers[1..4] which should be [2, 3, 4]
    _ = yield Check(s.len == 3, "slice should have 3 elements")
    _ = yield Check(2 in s.elements, "slice should contain 2")
    _ = yield Check(3 in s.elements, "slice should contain 3")
    _ = yield Check(4 in s.elements, "slice should contain 4")

    return Passed("subslice from vec")


@test
def test_rslice_equiv():
    """Test rslice output equals normalized memory layout."""
    _ = yield At("test_slice")
    _ = yield Run()

    # Get structured output from rslice
    s = yield Cmd("rslice s").tag("equiv_slice").map(rslice_output)

    # Get raw memory layout (&[T] is fat pointer: ptr + len)
    mem = yield Cmd("memory read -count 2 -format x -size 8 &s").tag("equiv_mem").map(memory_read)

    # Normalize both to comparable dicts
    our_data = wrap(s)
    raw_data = wrap_memory_as_slice(mem)

    # Compare normalized values
    _ = yield Check(
        our_data["ptr"] == raw_data["ptr"],
        f"ptr mismatch: {hex(our_data['ptr'])} != {hex(raw_data['ptr'])}"
    )
    _ = yield Check(
        our_data["len"] == raw_data["len"],
        f"len mismatch: {our_data['len']} != {raw_data['len']}"
    )

    return Passed("equivalence test")


# ============================================================================
# Test Suite
# ============================================================================

ALL_TESTS = [
    test_rslice_basic,
    test_rslice_fat_pointer,
    test_rslice_equiv,
    test_rslice_hexdump,
    test_rslice_subslice,
]


# ============================================================================
# CLI
# ============================================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(description="Run rslice tests with DSL")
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
            # test_rslice_basic
            "rslice_basic": '&[u32] ptr=0x100604068 len=3\n[2, 3, 4]',
            # test_rslice_fat_pointer
            "fatptr_mem": '0x16fdfda18: 0x0000000100604068 0x0000000000000003',
            "fatptr_slice": '&[u32] ptr=0x100604068 len=3\n[2, 3, 4]',
            # test_rslice_equiv (ptr=0x100604068, len=3)
            "equiv_slice": '&[u32] ptr=0x100604068 len=3\n[2, 3, 4]',
            "equiv_mem": '0x16fdfda18: 0x0000000100604068 0x0000000000000003',
            # test_rslice_hexdump
            "hexdump_byte": '0x100604068  02 00 00 00 03 00 00 00  ........',
            "hexdump_word": '0x100604068  00000002 00000003 00000004',
            # test_rslice_subslice
            "subslice": '&[u32] ptr=0x100604068 len=3\n[2, 3, 4]',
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
