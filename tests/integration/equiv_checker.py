#!/usr/bin/env python3
"""Test that our commands produce the same values as LLDB equivalents.

This script:
1. Runs our command (e.g., rvec v) and parses structured output
2. Runs LLDB equivalent commands and parses raw output
3. Compares expected fields (ptr, len, cap, etc.)

Usage:
    python equiv_checker.py [command_name]
    python equiv_checker.py rvec
    python equiv_checker.py  # runs all
"""

import subprocess
import re
import sys
import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

# Add parent to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from lldb_rust.command_spec import COMMAND_SPECS, CommandSpec


@dataclass
class TestResult:
    """Result of a single test."""
    command: str
    passed: bool
    our_values: Dict[str, any]
    lldb_values: Dict[str, any]
    error: Optional[str] = None


# Path to test binary
HARNESS_DIR = os.path.join(os.path.dirname(__file__), '..', '..', 'test_harness')
BINARY = os.path.join(HARNESS_DIR, 'target', 'debug', 'test_harness')


def parse_our_output(output: str, cmd_name: str) -> Dict[str, any]:
    """Parse output from our command to extract field values."""
    values = {}

    # Common patterns in our output
    # ptr=0x12345678 or ptr: 0x12345678
    ptr_match = re.search(r'ptr[=:]\s*(0x[0-9a-fA-F]+)', output)
    if ptr_match:
        values['ptr'] = int(ptr_match.group(1), 16)

    # len=5 or len: 5
    len_match = re.search(r'len[=:]\s*(\d+)', output)
    if len_match:
        values['len'] = int(len_match.group(1))

    # cap=8 or cap: 8
    cap_match = re.search(r'cap[=:]\s*(\d+)', output)
    if cap_match:
        values['cap'] = int(cap_match.group(1))

    # elem_size for Vec/slice
    elem_match = re.search(r'elem_size[=:]\s*(\d+)', output)
    if elem_match:
        values['elem_size'] = int(elem_match.group(1))

    return values


def parse_lldb_expr_output(output: str) -> Optional[int]:
    """Parse LLDB expr output to extract integer value."""
    # LLDB outputs like: (uintptr_t) $0 = 140734567890
    # or: (uintptr_t) $0 = 0x00007fff5fbff8c0

    # Try hex first
    hex_match = re.search(r'=\s*(0x[0-9a-fA-F]+)', output)
    if hex_match:
        return int(hex_match.group(1), 16)

    # Try decimal
    dec_match = re.search(r'=\s*(\d+)', output)
    if dec_match:
        return int(dec_match.group(1))

    return None


def run_lldb_commands(commands: List[str]) -> Tuple[str, int]:
    """Run LLDB with given commands, return (output, returncode)."""
    # Build command sequence
    lldb_input = '\n'.join(commands + ['quit'])

    try:
        result = subprocess.run(
            ['lldb', BINARY],
            input=lldb_input,
            capture_output=True,
            text=True,
            timeout=30,
        )
        return result.stdout + result.stderr, result.returncode
    except subprocess.TimeoutExpired:
        return "TIMEOUT", 1
    except Exception as e:
        return str(e), 1


def test_rvec_equiv() -> TestResult:
    """Test rvec against LLDB equivalents."""
    spec = COMMAND_SPECS['rvec']

    # Commands to run our rvec
    our_commands = spec.test_setup + [
        f'rvec {spec.test_sym}',
    ]

    our_output, rc = run_lldb_commands(our_commands)
    if rc != 0 and 'error' in our_output.lower():
        return TestResult('rvec', False, {}, {}, f"Our command failed: {our_output}")

    our_values = parse_our_output(our_output, 'rvec')

    # Commands to run LLDB equivalents
    lldb_commands = spec.test_setup + [
        f'expr -R -- ((uintptr_t*)&{spec.test_sym})[0]',  # ptr
        f'expr -R -- ((uintptr_t*)&{spec.test_sym})[1]',  # cap
        f'expr -R -- ((uintptr_t*)&{spec.test_sym})[2]',  # len
    ]

    lldb_output, rc = run_lldb_commands(lldb_commands)

    # Parse LLDB output - extract values from each expr command
    lldb_values = {}
    expr_results = re.findall(r'\(uintptr_t\)[^=]*=\s*(\d+|0x[0-9a-fA-F]+)', lldb_output)

    if len(expr_results) >= 3:
        lldb_values['ptr'] = int(expr_results[0], 16) if expr_results[0].startswith('0x') else int(expr_results[0])
        lldb_values['cap'] = int(expr_results[1], 16) if expr_results[1].startswith('0x') else int(expr_results[1])
        lldb_values['len'] = int(expr_results[2], 16) if expr_results[2].startswith('0x') else int(expr_results[2])

    # Compare expected fields
    errors = []
    for field in spec.expected_fields:
        if field not in our_values:
            errors.append(f"Our output missing '{field}'")
        elif field not in lldb_values:
            errors.append(f"LLDB output missing '{field}'")
        elif our_values[field] != lldb_values[field]:
            errors.append(f"'{field}' mismatch: ours={our_values[field]} lldb={lldb_values[field]}")

    passed = len(errors) == 0
    error = '; '.join(errors) if errors else None

    return TestResult('rvec', passed, our_values, lldb_values, error)


def test_command(cmd_name: str) -> TestResult:
    """Test a command against its LLDB equivalent."""
    if cmd_name == 'rvec':
        return test_rvec_equiv()
    # Add more commands here as we implement them
    return TestResult(cmd_name, False, {}, {}, f"No test implemented for '{cmd_name}'")


def run_all_tests() -> List[TestResult]:
    """Run all command tests."""
    results = []
    for cmd_name in ['rvec']:  # Start with just rvec
        print(f"Testing {cmd_name}...", end=' ', flush=True)
        result = test_command(cmd_name)
        print("PASS" if result.passed else f"FAIL: {result.error}")
        results.append(result)
    return results


def main():
    # Ensure binary exists
    if not os.path.exists(BINARY):
        print(f"Test binary not found: {BINARY}")
        print("Run 'make build' first")
        sys.exit(1)

    if len(sys.argv) > 1:
        cmd_name = sys.argv[1]
        result = test_command(cmd_name)
        print(f"\n{cmd_name}: {'PASS' if result.passed else 'FAIL'}")
        if result.our_values:
            print(f"  Our values:  {result.our_values}")
        if result.lldb_values:
            print(f"  LLDB values: {result.lldb_values}")
        if result.error:
            print(f"  Error: {result.error}")
        sys.exit(0 if result.passed else 1)
    else:
        results = run_all_tests()
        passed = sum(1 for r in results if r.passed)
        total = len(results)
        print(f"\n{passed}/{total} tests passed")
        sys.exit(0 if passed == total else 1)


if __name__ == '__main__':
    main()
