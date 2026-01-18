#!/usr/bin/env python3
"""
Example tests using the Free Monad DSL built on `returns`.

Tests are pure descriptions that can be:
- Executed against real LLDB
- Generated as .lldb scripts
- Run with mock responses
- Validated without execution
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from lldb_rust.testing import (
    # DSL core
    test, TestScript,
    # Instructions
    At, Run, Cmd, Check, Step, Continue, Log,
    # Results
    Passed, Failed,
    # Runners
    LLDBRunner, ScriptGenerator, MockRunner, DryRunner,
    # Parsers
    rvec_output, rstring_output, memory_read,
    VecOutput, MemoryOutput,
    # Normalization
    wrap, wrap_memory_as_vec,
)


# ============================================================================
# Test Scripts
# ============================================================================

@test
def test_rvec_basic():
    """Test basic rvec output parsing."""
    _ = yield At("test_vec")
    _ = yield Run()

    # Execute rvec and parse output into VecOutput
    vec = yield Cmd("rvec v").tag("rvec_basic").map(rvec_output)

    # Type-safe assertions on parsed data
    _ = yield Check(vec.ptr != 0, "ptr should be non-zero")
    _ = yield Check(vec.len == 5, f"len should be 5, got {vec.len}")
    _ = yield Check(vec.cap >= vec.len, "cap >= len")
    _ = yield Check(vec.elements == [1, 2, 3, 4, 5], "elements match")

    return Passed("rvec basic")


@test
def test_rvec_memory_crossref():
    """Test that rvec ptr matches raw memory."""
    _ = yield At("test_vec")
    _ = yield Run()

    # Get structured output from rvec
    vec = yield Cmd("rvec v").tag("crossref_vec").map(rvec_output)

    # Get raw memory layout
    mem = yield Cmd("memory read -count 3 -format x -size 8 &v").tag("crossref_mem").map(memory_read)

    # Cross-reference: ptr should appear in raw memory
    _ = yield Check(
        vec.ptr in mem,  # MemoryOutput supports `in` operator
        f"ptr {hex(vec.ptr)} should be in {[hex(v) for v in mem.values]}"
    )

    return Passed("memory cross-reference")


@test
def test_rvec_equiv():
    """Test rvec output equals normalized memory layout."""
    _ = yield At("test_vec")
    _ = yield Run()

    # Get structured output from rvec
    vec = yield Cmd("rvec v").tag("equiv_vec").map(rvec_output)

    # Get raw memory layout (Vec layout: ptr, len, cap)
    mem = yield Cmd("memory read -count 3 -format x -size 8 &v").tag("equiv_mem").map(memory_read)

    # Normalize both to comparable dicts
    our_data = wrap(vec)
    raw_data = wrap_memory_as_vec(mem)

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
def test_rvec_hexdump():
    """Test rvec hexdump modes."""
    _ = yield At("test_vec")
    _ = yield Run()

    # Byte mode
    out_b = yield Cmd("rvec v -b").tag("hexdump_byte")
    _ = yield Check("01 00 00 00" in out_b, "byte dump shows element 1")

    # Word mode
    out_w = yield Cmd("rvec v -w").tag("hexdump_word")
    _ = yield Check("00000001" in out_w, "word dump shows element 1")

    return Passed("hexdump modes")


@test
def test_xv_access():
    """Test xv element access command."""
    _ = yield At("test_vec")
    _ = yield Run()

    # Single element
    out = yield Cmd("xv v 0").tag("xv_single")
    _ = yield Check("0x00000001" in out, "element 0 is 1")

    # Range
    out = yield Cmd("xv v 0 3").tag("xv_range")
    _ = yield Check("0x00000001" in out and "0x00000002" in out, "range works")

    # Out of bounds
    out = yield Cmd("xv v 100").tag("xv_oob")
    _ = yield Check("out of bounds" in out, "bounds check works")

    return Passed("xv access")


@test
def test_rinspect_vec():
    """Test rinspect auto-detects Vec."""
    _ = yield At("test_vec")
    _ = yield Run()

    out = yield Cmd("rinspect v").tag("rinspect")
    _ = yield Check("[vec:" in out, "detected as vec")
    _ = yield Check("len=" in out, "shows len")

    return Passed("rinspect vec")


@test
def test_rvars():
    """Test rvars frame variable listing."""
    _ = yield At("test_vec")
    _ = yield Run()

    # Use -a to include function arguments (v is an argument, not a local)
    out = yield Cmd("rvars -a").tag("rvars")
    _ = yield Check("[frame:" in out, "shows frame header")
    _ = yield Check("v" in out, "shows variable v")

    return Passed("rvars")


# ============================================================================
# Test Suite
# ============================================================================

ALL_TESTS = [
    test_rvec_basic,
    test_rvec_memory_crossref,
    test_rvec_equiv,
    test_rvec_hexdump,
    test_xv_access,
    test_rinspect_vec,
    test_rvars,
]


# ============================================================================
# CLI
# ============================================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(description="Run tests with DSL")
    parser.add_argument("--dry-run", action="store_true", help="Validate only")
    parser.add_argument("--generate", "-g", type=str, help="Generate .lldb script")
    parser.add_argument("--mock", action="store_true", help="Use mock responses")
    parser.add_argument("--list", "-l", action="store_true", help="List tests")
    parser.add_argument("tests", nargs="*", help="Specific tests to run")
    args = parser.parse_args()

    # Filter tests if specified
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

    # Select runner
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
        # Mock responses keyed by tag (explicit, no fragile substring matching)
        runner = MockRunner({
            # test_rvec_basic
            "rvec_basic": 'v: Vec<unsigned int> ptr=0x10065ddc0 len=5 cap=5\n[1, 2, 3, 4, 5]',
            # test_rvec_memory_crossref
            "crossref_vec": 'v: Vec<unsigned int> ptr=0x10065ddc0 len=5 cap=5\n[1, 2, 3, 4, 5]',
            "crossref_mem": '0x16fdfda18: 0x0000000000000005 0x000000010065ddc0\n0x16fdfda28: 0x0000000000000005',
            # test_rvec_equiv (ptr=0x10065ddc0, len=5, cap=5)
            "equiv_vec": 'v: Vec<unsigned int> ptr=0x10065ddc0 len=5 cap=5\n[1, 2, 3, 4, 5]',
            "equiv_mem": '0x16fdfda18: 0x000000010065ddc0 0x0000000000000005\n0x16fdfda28: 0x0000000000000005',
            # test_rvec_hexdump
            "hexdump_byte": '0x10065ddc0  01 00 00 00 02 00 00 00',
            "hexdump_word": '0x10065ddc0  00000001 00000002',
            # test_xv_access
            "xv_single": '0x10065ddc0: 0x00000001',
            "xv_range": '0x10065ddc0: 0x00000001 0x00000002 0x00000003',
            "xv_oob": 'index 100 out of bounds (len=5)',
            # test_rinspect_vec
            "rinspect": '[vec: alloc::vec::Vec<unsigned int>]\nptr=0x1000 len=5 cap=5',
            # test_rvars
            "rvars": '[frame: test_vec()]\n  v   Vec<u32>   len=5',
        })
    else:
        print("=== LLDB Run ===\n")
        if not os.path.exists(binary):
            print(f"Binary not found: {binary}")
            print("Run 'make build' first")
            sys.exit(1)
        runner = LLDBRunner(binary)

    # Run tests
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
            if hasattr(result, 'output') and result.output:
                print(result.output)

    print(f"\n{passed} passed, {failed} failed")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
