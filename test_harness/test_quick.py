#!/usr/bin/env python3
"""Quick test for recording REPL - focuses on the stepping issue."""
import pexpect
import sys
import os

os.chdir(os.path.expanduser("~/.lldb"))

binary = "test_harness/target/debug/test_harness"
c = pexpect.spawn(f'lldb {binary}', timeout=10, encoding='utf-8')
c.logfile = sys.stdout

try:
    c.expect(r'\(lldb\)')
    c.sendline('rsession start test')
    c.expect(r'\(rec\)')

    c.sendline('b test_vec')
    c.expect(r'\[setup\]')

    c.sendline('run')
    c.expect(r'stopped', timeout=10)
    c.expect(r'\[setup\]')

    print("\n=== Now testing 'n' command ===\n")
    c.sendline('n')
    idx = c.expect([r'error:', r'\[step', r'\[setup\]'], timeout=5)

    if idx == 0:
        print("\n*** FAIL: 'n' got error ***\n")
    elif idx == 1:
        print("\n*** OK: 'n' worked (categorized as step) ***\n")
    else:
        print("\n*** PARTIAL: 'n' worked but categorized as setup ***\n")

    c.sendline('done')
    c.expect(r'Recording complete')
    c.sendline('quit')
    c.sendline('y')

except pexpect.TIMEOUT:
    print("\n*** TIMEOUT ***")
except Exception as e:
    print(f"\n*** ERROR: {e} ***")
finally:
    c.close()
