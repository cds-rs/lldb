# Makefile for lldb_rust test harness
# Run from ~/.lldb directory

HARNESS_DIR = test_harness
BINARY = $(HARNESS_DIR)/target/debug/test_harness

.PHONY: build test interactive clean quick

# Build the test binary
build:
	cd $(HARNESS_DIR) && cargo build

# Run automated test script
test: build
	lldb $(BINARY) -s $(HARNESS_DIR)/test.lldb

# Run interactive session
interactive: build
	lldb $(BINARY) -s $(HARNESS_DIR)/interactive.lldb

# Quick test - just load and break at main
quick: build
	lldb $(BINARY) -o "b main" -o "run"

# Test session recording
session: build
	lldb $(BINARY) -o "rsession start 'Vec Inspection'" \
		-o "b test_vec" -o "run" \
		-o "rvec v" -o "c" -o "rvec v" \
		-o "rsession show" \
		-o "rsession markdown" \
		-o "quit"

# Test watch functionality
watch: build
	lldb $(BINARY) \
		-o "b test_watch_realloc" \
		-o "run" \
		-o "n" \
		-o "n" \
		-o "n" \
		-o "rvec v --watch" \
		-o "c" \
		-o "rup" \
		-o "rvec v --diff" \
		-o "quit"

# Test recording REPL (requires pexpect: pip install pexpect)
test-repl: build
	cd $(CURDIR) && python3 $(HARNESS_DIR)/test_repl.py

# Quick manual test of recording REPL - just starts it
test-repl-manual: build
	@echo "=== Manual REPL test ==="
	@echo "Try: b test_vec, run, n, rvec v, done"
	lldb $(BINARY) -o 'rsession start "manual test"'

# Quick expect-based test
test-repl-quick: build
	python3 $(HARNESS_DIR)/test_quick.py

# Test query system on Box types
test-query: build
	lldb $(BINARY) -s $(HARNESS_DIR)/test_query.lldb

# Interactive query exploration
query: build
	@echo "=== Query System Test ==="
	@echo "Try: rexplore b, rquery b, rbox_smart b"
	lldb $(BINARY) -o "b test_box" -o "run"

# Clean build artifacts
clean:
	cd $(HARNESS_DIR) && cargo clean
