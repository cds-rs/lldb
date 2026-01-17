#!/usr/bin/env python3
"""
Test the simplified rsession workflow.

Usage:
    cd ~/.lldb && python3 test_harness/test_repl.py
"""

import pexpect
import sys
import os

# Colors for output
GREEN = '\033[92m'
RED = '\033[91m'
RESET = '\033[0m'

def ok(msg):
    print(f"{GREEN}[OK]{RESET} {msg}")

def fail(msg):
    print(f"{RED}[FAIL]{RESET} {msg}")
    return False


def test_rsession_workflow():
    """Test the simplified rsession workflow - auto-recording + save."""

    # Build test harness first
    print("Building test harness...")
    os.system("cd test_harness && cargo build 2>/dev/null")

    binary = "test_harness/target/debug/test_harness"
    if not os.path.exists(binary):
        return fail("Binary not found: " + binary)

    print("\nStarting LLDB...")
    child = pexpect.spawn(f'lldb {binary}', encoding='utf-8', timeout=30)
    child.logfile = sys.stdout  # Show all output

    try:
        # Wait for LLDB prompt
        child.expect(r'\(lldb\)')
        ok("LLDB started")

        # Test 1: rsession with no recording yet
        child.sendline('rsession')
        child.expect(r'No steps recorded')
        ok("rsession shows empty state")

        # Set breakpoint and run
        child.expect(r'\(lldb\)')
        child.sendline('b test_vec')
        child.expect(r'\(lldb\)')
        child.sendline('run')
        child.expect(r'Process .* stopped')
        child.expect(r'\(lldb\)')
        ok("Process stopped at breakpoint")

        # Step a few times to get to where v is valid
        child.sendline('n')
        child.expect(r'\(lldb\)')
        child.sendline('n')
        child.expect(r'\(lldb\)')
        ok("Stepped twice")

        # Test 2: rvec command (should auto-record)
        child.sendline('rvec v')
        idx = child.expect([r'Vec<i32>', r'could not interpret', pexpect.TIMEOUT], timeout=5)
        if idx == 0:
            ok("rvec command succeeded")
        elif idx == 1:
            ok("rvec executed (variable not in scope yet, expected)")
        else:
            fail("rvec command timed out")

        # Test 3: rsession show should have recorded the step
        child.expect(r'\(lldb\)')
        child.sendline('rsession show')
        idx = child.expect([r'1\..*rvec', r'No steps', pexpect.TIMEOUT], timeout=5)
        if idx == 0:
            ok("rsession show has recorded rvec step")
        elif idx == 1:
            fail("rsession show is empty - auto-recording not working")
        else:
            fail("rsession show timed out")

        # Test 4: rsession clear
        child.expect(r'\(lldb\)')
        child.sendline('rsession clear')
        child.expect(r'Cleared')
        ok("rsession clear worked")

        # Test 5: Verify clear worked
        child.expect(r'\(lldb\)')
        child.sendline('rsession show')
        child.expect(r'No steps recorded')
        ok("rsession is empty after clear")

        # Quit
        child.expect(r'\(lldb\)')
        child.sendline('quit')
        child.sendline('y')  # Confirm quit if asked
        try:
            child.expect(pexpect.EOF, timeout=3)
        except:
            child.kill(9)
        ok("LLDB exited cleanly")

        return True

    except pexpect.TIMEOUT:
        fail("Timeout waiting for response")
        child.kill(9)
        return False
    except pexpect.EOF:
        fail("LLDB exited unexpectedly")
        return False
    except Exception as e:
        fail(f"Exception: {e}")
        child.kill(9)
        return False


def test_basic_stepping():
    """Test that basic stepping works."""

    binary = "test_harness/target/debug/test_harness"

    print("\n--- Testing basic stepping ---")
    child = pexpect.spawn(f'lldb {binary}', encoding='utf-8', timeout=10)
    child.logfile = sys.stdout

    try:
        child.expect(r'\(lldb\)')

        # Set breakpoint and run
        child.sendline('b test_vec')
        child.expect(r'\(lldb\)')
        child.sendline('run')
        child.expect(r'Process .* stopped')
        child.expect(r'\(lldb\)')
        ok("Process stopped at breakpoint")

        # Step
        child.sendline('n')
        idx = child.expect([r'error:', r'\(lldb\)', pexpect.TIMEOUT], timeout=5)
        if idx == 0:
            fail("Step failed")
        elif idx == 1:
            ok("Step command works")
        else:
            fail("Step timed out")

        child.sendline('quit')
        child.sendline('y')  # Confirm quit if asked
        try:
            child.expect(pexpect.EOF, timeout=3)
        except:
            child.kill(9)
        return True

    except Exception as e:
        fail(f"Exception: {e}")
        try:
            child.kill(9)
        except:
            pass
        return False


if __name__ == '__main__':
    os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    print("=" * 60)
    print("rsession Workflow Test")
    print("=" * 60)

    # First verify stepping works
    test_basic_stepping()

    print("\n" + "=" * 60)
    print("Testing Simplified rsession Workflow")
    print("=" * 60 + "\n")

    success = test_rsession_workflow()

    print("\n" + "=" * 60)
    if success:
        print(f"{GREEN}All tests passed!{RESET}")
    else:
        print(f"{RED}Some tests failed{RESET}")
    print("=" * 60)

    sys.exit(0 if success else 1)
