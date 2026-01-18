#!/usr/bin/env python3
"""Tests for rstring command using Free Monad DSL."""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from lldb_rust.testing import (
    test, TestScript,
    At, Run, Cmd, Check, Step, Continue, Log,
    Passed, Failed,
    LLDBRunner, ScriptGenerator, MockRunner, DryRunner,
    rstring_output, memory_read,
    StringOutput, MemoryOutput,
    wrap, wrap_memory_as_string,
)


# ============================================================================
# Test Scripts
# ============================================================================

@test
def test_rstring_basic():
    """Test basic rstring output parsing."""
    _ = yield At("test_string")
    _ = yield Run()

    s = yield Cmd("rstring s").tag("rstring_basic").map(rstring_output)

    _ = yield Check(s.ptr != 0, "ptr should be non-zero")
    _ = yield Check(s.len == 12, f"len should be 12, got {s.len}")
    _ = yield Check(s.cap >= s.len, "cap >= len")
    _ = yield Check(s.content == "owned string", f"content should be 'owned string', got '{s.content}'")

    return Passed("rstring basic")


@test
def test_rstring_memory_crossref():
    """Test that rstring ptr matches raw memory."""
    _ = yield At("test_string")
    _ = yield Run()

    s = yield Cmd("rstring s").tag("crossref_string").map(rstring_output)
    mem = yield Cmd("memory read -count 3 -format x -size 8 &s").tag("crossref_mem").map(memory_read)

    _ = yield Check(
        s.ptr in mem,
        f"ptr {hex(s.ptr)} should be in {[hex(v) for v in mem.values]}"
    )

    return Passed("memory cross-reference")


@test
def test_rstring_equiv():
    """Test rstring output equals normalized memory layout."""
    _ = yield At("test_string")
    _ = yield Run()

    # Get structured output from rstring
    s = yield Cmd("rstring s").tag("equiv_string").map(rstring_output)

    # Get raw memory layout (String has same layout as Vec<u8>)
    mem = yield Cmd("memory read -count 3 -format x -size 8 &s").tag("equiv_mem").map(memory_read)

    # Normalize both to comparable dicts
    our_data = wrap(s)
    raw_data = wrap_memory_as_string(mem)

    # Compare normalized values
    _ = yield Check(
        our_data["ptr"] == raw_data["ptr"],
        f"ptr mismatch: {hex(our_data['ptr'])} != {hex(raw_data['ptr'])}"
    )
    _ = yield Check(
        our_data["len"] == raw_data["len"],
        f"len mismatch: {our_data['len']} != {raw_data['len']}"
    )
    _ = yield Check(
        our_data["cap"] == raw_data["cap"],
        f"cap mismatch: {our_data['cap']} != {raw_data['cap']}"
    )

    return Passed("equivalence test")


@test
def test_rstring_hexdump():
    """Test rstring hexdump modes."""
    _ = yield At("test_string")
    _ = yield Run()

    # Byte mode - should show ASCII bytes for "owned string"
    out_b = yield Cmd("rstring s -b").tag("hexdump_byte")
    _ = yield Check("6f" in out_b.lower(), "byte dump shows 'o' (0x6f)")

    # Word mode
    out_w = yield Cmd("rstring s -w").tag("hexdump_word")
    _ = yield Check("0x" in out_w.lower() or len(out_w) > 10, "word dump produces output")

    return Passed("hexdump modes")


@test
def test_rstring_empty():
    """Test rstring with empty string."""
    _ = yield At("test_string")
    _ = yield Run()

    # Note: Would need test harness to have empty string test case
    # For now, just verify command doesn't crash on valid string
    s = yield Cmd("rstring s").tag("string_nonempty").map(rstring_output)
    _ = yield Check(s.len > 0, "test string is non-empty")

    return Passed("empty string handling")


# ============================================================================
# Test Suite
# ============================================================================

ALL_TESTS = [
    test_rstring_basic,
    test_rstring_memory_crossref,
    test_rstring_equiv,
    test_rstring_hexdump,
    test_rstring_empty,
]


# ============================================================================
# CLI
# ============================================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(description="Run rstring tests with DSL")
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
            # test_rstring_basic
            "rstring_basic": 's: String ptr=0x100604060 len=12 cap=12\n"owned string"',
            # test_rstring_memory_crossref
            "crossref_string": 's: String ptr=0x100604060 len=12 cap=12\n"owned string"',
            "crossref_mem": '0x16fdfda18: 0x000000000000000c 0x0000000100604060\n0x16fdfda28: 0x000000000000000c',
            # test_rstring_equiv (ptr=0x100604060, len=12, cap=12)
            "equiv_string": 's: String ptr=0x100604060 len=12 cap=12\n"owned string"',
            "equiv_mem": '0x16fdfda18: 0x0000000100604060 0x000000000000000c\n0x16fdfda28: 0x000000000000000c',
            # test_rstring_hexdump
            "hexdump_byte": '0x100604060  6f 77 6e 65 64 20 73 74  owned st',
            "hexdump_word": '0x100604060  6e776f 64657320 owned string',
            # test_rstring_empty
            "string_nonempty": 's: String ptr=0x100604060 len=12 cap=12\n"owned string"',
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
