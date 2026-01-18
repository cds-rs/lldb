#!/usr/bin/env python3
"""Tests for rstruct command using Free Monad DSL."""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from lldb_rust.testing import (
    test, TestScript,
    At, Run, Cmd, Check, Step, Continue, Log,
    Passed, Failed,
    LLDBRunner, ScriptGenerator, MockRunner, DryRunner,
    rstruct_output,
    StructOutput,
)


# ============================================================================
# Test Scripts
# ============================================================================

@test
def test_rstruct_basic():
    """Test basic rstruct output parsing."""
    _ = yield At("test_struct")
    _ = yield Run()

    s = yield Cmd("rstruct p").tag("rstruct_basic").map(rstruct_output)

    _ = yield Check(s.address != 0, "address should be non-zero")
    _ = yield Check(s.size > 0, "size should be positive")
    _ = yield Check("Person" in s.type_name, f"type_name should contain 'Person', got '{s.type_name}'")

    return Passed("rstruct basic")


@test
def test_rstruct_fields():
    """Test rstruct shows struct fields."""
    _ = yield At("test_struct")
    _ = yield Run()

    s = yield Cmd("rstruct p").tag("rstruct_fields").map(rstruct_output)

    field_names = [f.name for f in s.fields]
    _ = yield Check("name" in field_names, "should have 'name' field")
    _ = yield Check("age" in field_names, "should have 'age' field")
    _ = yield Check("location" in field_names, "should have 'location' field")

    return Passed("struct fields")


@test
def test_rstruct_nested():
    """Test rstruct handles nested structs."""
    _ = yield At("test_struct")
    _ = yield Run()

    out = yield Cmd("rstruct p").tag("rstruct_nested")

    # Person has nested Point in 'location' field
    _ = yield Check("location" in out, "should show 'location' field")
    # Nested struct should show its fields too
    _ = yield Check("x" in out or "Point" in out, "should show nested Point")

    return Passed("nested struct")


@test
def test_rstruct_vec_field():
    """Test rstruct shows Vec field with preview."""
    _ = yield At("test_struct")
    _ = yield Run()

    out = yield Cmd("rstruct p").tag("rstruct_vec")

    # Person has 'scores' field which is Vec<i32>
    _ = yield Check("scores" in out, "should show 'scores' field")
    _ = yield Check("Vec" in out or "len=" in out, "should show Vec info")

    return Passed("vec field")


@test
def test_rstruct_string_field():
    """Test rstruct shows String field with preview."""
    _ = yield At("test_struct")
    _ = yield Run()

    out = yield Cmd("rstruct p").tag("rstruct_string")

    # Person has 'name' field which is String
    _ = yield Check("name" in out, "should show 'name' field")
    _ = yield Check("Alice" in out or "String" in out, "should show String content or type")

    return Passed("string field")


@test
def test_rstruct_simple():
    """Test rstruct with simple struct (Point)."""
    _ = yield At("test_box_struct")
    _ = yield Run()

    # Dereference the box to get the Point
    out = yield Cmd("rstruct *b").tag("rstruct_point")

    _ = yield Check("x" in out, "should show 'x' field")
    _ = yield Check("y" in out, "should show 'y' field")
    _ = yield Check("100" in out, "x should be 100")
    _ = yield Check("200" in out, "y should be 200")

    return Passed("simple struct")


# ============================================================================
# Test Suite
# ============================================================================

ALL_TESTS = [
    test_rstruct_basic,
    test_rstruct_fields,
    test_rstruct_nested,
    test_rstruct_vec_field,
    test_rstruct_string_field,
    test_rstruct_simple,
]


# ============================================================================
# CLI
# ============================================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(description="Run rstruct tests with DSL")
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
            # test_rstruct_basic
            "rstruct_basic": '''Person @ 0x16fdfdab0 (72 bytes) {
  name: String = String len=5 "Alice"
  age: u32 = 30
  location: Point {
    x: i32 = 10
    y: i32 = 20
  }
  scores: Vec<i32> = Vec len=3 cap=3 [95, 87, 92]
}''',
            # test_rstruct_fields
            "rstruct_fields": '''Person @ 0x16fdfdab0 (72 bytes) {
  name: String = String len=5 "Alice"
  age: u32 = 30
  location: Point {
    x: i32 = 10
    y: i32 = 20
  }
  scores: Vec<i32> = Vec len=3 cap=3 [95, 87, 92]
}''',
            # test_rstruct_nested
            "rstruct_nested": '''Person @ 0x16fdfdab0 (72 bytes) {
  name: String = String len=5 "Alice"
  age: u32 = 30
  location: Point {
    x: i32 = 10
    y: i32 = 20
  }
  scores: Vec<i32> = Vec len=3 cap=3 [95, 87, 92]
}''',
            # test_rstruct_vec
            "rstruct_vec": '''Person @ 0x16fdfdab0 (72 bytes) {
  name: String = String len=5 "Alice"
  age: u32 = 30
  location: Point {
    x: i32 = 10
    y: i32 = 20
  }
  scores: Vec<i32> = Vec len=3 cap=3 [95, 87, 92]
}''',
            # test_rstruct_string
            "rstruct_string": '''Person @ 0x16fdfdab0 (72 bytes) {
  name: String = String len=5 "Alice"
  age: u32 = 30
  location: Point {
    x: i32 = 10
    y: i32 = 20
  }
  scores: Vec<i32> = Vec len=3 cap=3 [95, 87, 92]
}''',
            # test_rstruct_simple
            "rstruct_point": '''Point @ 0x1006040c0 (8 bytes) {
  x: i32 = 100
  y: i32 = 200
}''',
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
            if hasattr(result, 'output') and result.output:
                print(result.output)

    print(f"\n{passed} passed, {failed} failed")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
