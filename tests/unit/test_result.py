"""Unit tests for Result monad."""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

from lldb_rust.result import Result


class TestResult:
    """Tests for Result monad operations."""

    def test_ok_creation(self):
        """Result.ok() wraps a value."""
        r = Result.ok(42)
        assert r
        assert r.value == 42

    def test_err_creation(self):
        """Result.err() wraps an error."""
        r = Result.err("something went wrong")
        assert not r
        assert r.value is None

    def test_of_success(self):
        """Result.of captures successful function result."""
        r = Result.of(lambda: 42)
        assert r
        assert r.value == 42

    def test_of_failure(self):
        """Result.of captures exceptions as Err."""
        def failing():
            raise ValueError("oops")

        r = Result.of(failing)
        assert not r
        assert "oops" in str(r.error)

    def test_map_ok(self):
        """map transforms Ok values."""
        r = Result.ok(10).map(lambda x: x * 2)
        assert r.value == 20

    def test_map_err(self):
        """map passes through Err unchanged."""
        r = Result.err("error").map(lambda x: x * 2)
        assert not r
        assert r.error == "error"

    def test_flat_map_ok(self):
        """flat_map chains Result-returning functions."""
        r = Result.ok(10).flat_map(lambda x: Result.ok(x * 2))
        assert r.value == 20

    def test_flat_map_err_input(self):
        """flat_map passes through input Err."""
        r = Result.err("first").flat_map(lambda x: Result.ok(x * 2))
        assert not r
        assert r.error == "first"

    def test_flat_map_err_output(self):
        """flat_map captures Err from function."""
        r = Result.ok(10).flat_map(lambda x: Result.err("second"))
        assert not r
        assert r.error == "second"

    def test_fold_ok(self):
        """fold calls on_ok for Ok values."""
        r = Result.ok(10)
        result = r.fold(
            on_ok=lambda x: f"got {x}",
            on_err=lambda e, ctx: f"failed: {e}"
        )
        assert result == "got 10"

    def test_fold_err(self):
        """fold calls on_err for Err values."""
        r = Result.err("oops")
        result = r.fold(
            on_ok=lambda x: f"got {x}",
            on_err=lambda e, ctx: f"failed: {e}"
        )
        assert result == "failed: oops"

    def test_bool_ok(self):
        """Ok is truthy."""
        assert Result.ok(0)  # Even ok(0) is truthy
        assert Result.ok(False)  # Even ok(False) is truthy

    def test_bool_err(self):
        """Err is falsy."""
        assert not Result.err("error")

    def test_context_preserved(self):
        """Result.of preserves context kwargs."""
        r = Result.of(lambda: 42, source="test", line=10)
        assert r._context.get("source") == "test"
        assert r._context.get("line") == 10
