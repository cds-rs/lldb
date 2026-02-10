#!/usr/bin/env python3
"""Tests for rstr command using Free Monad DSL."""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from lldb_rust.testing import (
    test, TestScript,
    At, Run, Cmd, Check, Step, Continue, Log,
    Passed, Failed,
    LLDBRunner, ScriptGenerator, MockRunner, DryRunner,
    rstr_output, memory_read,
    StrOutput, MemoryOutput,
    wrap, wrap_memory_as_str,
)


# ============================================================================
# Test Scripts
# ============================================================================

@test
def test_rstr_basic():
    """Test basic rstr output parsing."""
    _ = yield At("test_str")
    _ = yield Run()

    s = yield Cmd("rstr s").tag("rstr_basic").map(rstr_output)

    _ = yield Check(s.ptr != 0, "ptr should be non-zero")
    _ = yield Check(s.len == 11, f"len should be 11, got {s.len}")
    _ = yield Check(s.content == "hello world", f"content should be 'hello world', got '{s.content}'")

    return Passed("rstr basic")


@test
def test_rstr_fat_pointer():
    """Test &str is a fat pointer (ptr + len)."""
    _ = yield At("test_str")
    _ = yield Run()

    # &str is 16 bytes on 64-bit: 8 for ptr, 8 for len
    mem = yield Cmd("memory read -count 2 -format x -size 8 &s").tag("fatptr_mem").map(memory_read)
    s = yield Cmd("rstr s").tag("fatptr_str").map(rstr_output)

    # First 8 bytes should be the pointer
    _ = yield Check(
        mem[0] == s.ptr or mem[1] == s.ptr,
        f"ptr {hex(s.ptr)} should be in fat pointer layout"
    )

    return Passed("fat pointer layout")


@test
def test_rstr_hexdump():
    """Test rstr hexdump modes."""
    _ = yield At("test_str")
    _ = yield Run()

    # Byte mode - should show ASCII bytes for "hello world"
    out_b = yield Cmd("rstr s -b").tag("hexdump_byte")
    _ = yield Check("68" in out_b.lower(), "byte dump shows 'h' (0x68)")

    # Word mode
    out_w = yield Cmd("rstr s -w").tag("hexdump_word")
    _ = yield Check(len(out_w) > 10, "word dump produces output")

    return Passed("hexdump modes")


@test
def test_rstr_static():
    """Test &str pointing to static string literal."""
    _ = yield At("test_str")
    _ = yield Run()

    s = yield Cmd("rstr s").tag("static_str").map(rstr_output)

    # Static strings are in read-only memory (typically high addresses)
    # Just verify it's a valid pointer and content matches
    _ = yield Check(s.ptr != 0, "ptr should be valid")
    _ = yield Check("hello" in s.content, "content should contain 'hello'")

    return Passed("static string")


@test
def test_rstr_equiv():
    """Test rstr output equals normalized memory layout."""
    _ = yield At("test_str")
    _ = yield Run()

    # Get structured output from rstr
    s = yield Cmd("rstr s").tag("equiv_str").map(rstr_output)

    # Get raw memory layout (&str is fat pointer: ptr + len)
    mem = yield Cmd("memory read -count 2 -format x -size 8 &s").tag("equiv_mem").map(memory_read)

    # Normalize both to comparable dicts
    our_data = wrap(s)
    raw_data = wrap_memory_as_str(mem)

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
    test_rstr_basic,
    test_rstr_fat_pointer,
    test_rstr_equiv,
    test_rstr_hexdump,
    test_rstr_static,
]


# ============================================================================
# CLI
# ============================================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(description="Run rstr tests with DSL")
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
            # test_rstr_basic
            "rstr_basic": 's: &str ptr=0x100003f50 len=11\n"hello world"',
            # test_rstr_fat_pointer
            "fatptr_mem": '0x16fdfda18: 0x0000000100003f50 0x000000000000000b',
            "fatptr_str": 's: &str ptr=0x100003f50 len=11\n"hello world"',
            # test_rstr_equiv (ptr=0x100003f50, len=11)
            "equiv_str": 's: &str ptr=0x100003f50 len=11\n"hello world"',
            "equiv_mem": '0x16fdfda18: 0x0000000100003f50 0x000000000000000b',
            # test_rstr_hexdump
            "hexdump_byte": '0x100003f50  68 65 6c 6c 6f 20 77 6f  hello wo',
            "hexdump_word": '0x100003f50  6c6c6568 6f77206f  hello wo',
            # test_rstr_static
            "static_str": 's: &str ptr=0x100003f50 len=11\n"hello world"',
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
