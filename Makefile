# Makefile for lldb_rust test harness
# Run from ~/.lldb directory

HARNESS_DIR = test_harness
BINARY = $(HARNESS_DIR)/target/debug/test_harness
TESTS_DIR = tests/integration

.PHONY: build test test-all test-unit test-integration clean quick
.PHONY: test-rvec test-rstring test-rstr test-rslice test-rbox test-rstruct
.PHONY: test-rinspect test-rvars test-equiv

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

# ============================================================================
# Granular Tests
# ============================================================================

# Run all tests (unit + integration)
test-all: test-unit test-integration

# Run unit tests (no LLDB required)
test-unit:
	python3 -m pytest tests/unit/ -v

# Run all integration tests
test-integration: test-rvec test-rinspect test-rvars

# Individual command tests
test-rvec: build
	@echo "=== Testing rvec ==="
	lldb $(BINARY) -s $(TESTS_DIR)/test_rvec.lldb

test-rstring: build
	@echo "=== Testing rstring ==="
	lldb $(BINARY) -s $(TESTS_DIR)/test_rstring.lldb

test-rstr: build
	@echo "=== Testing rstr ==="
	lldb $(BINARY) -s $(TESTS_DIR)/test_rstr.lldb

test-rslice: build
	@echo "=== Testing rslice ==="
	lldb $(BINARY) -s $(TESTS_DIR)/test_rslice.lldb

test-rbox: build
	@echo "=== Testing rbox ==="
	lldb $(BINARY) -s $(TESTS_DIR)/test_rbox.lldb

test-rstruct: build
	@echo "=== Testing rstruct ==="
	lldb $(BINARY) -s $(TESTS_DIR)/test_rstruct.lldb

test-rinspect: build
	@echo "=== Testing rinspect ==="
	lldb $(BINARY) -s $(TESTS_DIR)/test_rinspect.lldb

test-rvars: build
	@echo "=== Testing rvars ==="
	lldb $(BINARY) -s $(TESTS_DIR)/test_rvars.lldb

# Test LLDB equivalents match our output
test-equiv: build
	@echo "=== Testing LLDB equivalents ==="
	python3 $(TESTS_DIR)/equiv_checker.py

# ============================================================================
# DSL Tests (Free Monad style)
# ============================================================================

# All DSL test files
DSL_TESTS = $(wildcard $(TESTS_DIR)/test_*_dsl.py)

# Run all DSL tests with mock responses (fast, no LLDB)
test-dsl:
	@echo "=== DSL Tests (Mock) ==="
	@for f in $(DSL_TESTS); do python3 $$f --mock || exit 1; done

# Validate all DSL test structures
test-dsl-validate:
	@echo "=== DSL Tests (Dry Run) ==="
	@for f in $(DSL_TESTS); do python3 $$f --dry-run || exit 1; done

# Run all DSL tests against real LLDB
test-dsl-lldb: build
	@echo "=== DSL Tests (LLDB) ==="
	@for f in $(DSL_TESTS); do python3 $$f || exit 1; done

# Generate LLDB scripts from DSL tests
test-dsl-generate:
	@echo "=== Generating LLDB scripts ==="
	python3 $(TESTS_DIR)/test_rvec_dsl.py --generate $(TESTS_DIR)/generated_tests.lldb
	@echo "Written to $(TESTS_DIR)/generated_tests.lldb"

# List available DSL tests
test-dsl-list:
	@for f in $(DSL_TESTS); do echo "--- $$f ---"; python3 $$f --list; done
