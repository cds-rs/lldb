"""Unit tests for helper functions."""

import sys
import os
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

# Mock lldb module before importing helpers
mock_lldb = types.ModuleType("lldb")
mock_lldb.LLDB_INVALID_ADDRESS = 0xFFFFFFFFFFFFFFFF
mock_lldb.SBError = type("SBError", (), {})
mock_lldb.eStateExited = 10
sys.modules["lldb"] = mock_lldb


class TestShortType:
    """Tests for _short_type function."""

    def test_strips_alloc_vec(self):
        """Strips alloc::vec:: prefix."""
        from lldb_rust.hexarch.helpers import _short_type
        assert _short_type("alloc::vec::Vec<i32>") == "Vec<i32>"

    def test_strips_alloc_string(self):
        """Strips alloc::string:: prefix."""
        from lldb_rust.hexarch.helpers import _short_type
        assert _short_type("alloc::string::String") == "String"

    def test_strips_alloc_boxed(self):
        """Strips alloc::boxed:: prefix."""
        from lldb_rust.hexarch.helpers import _short_type
        assert _short_type("alloc::boxed::Box<i32>") == "Box<i32>"

    def test_strips_core_option(self):
        """Strips core::option:: prefix."""
        from lldb_rust.hexarch.helpers import _short_type
        assert _short_type("core::option::Option<i32>") == "Option<i32>"

    def test_strips_multiple_prefixes(self):
        """Handles nested types with multiple prefixes."""
        from lldb_rust.hexarch.helpers import _short_type
        result = _short_type("alloc::vec::Vec<alloc::string::String>")
        assert result == "Vec<String>"

    def test_truncates_long_types(self):
        """Truncates types longer than max_len."""
        from lldb_rust.hexarch.helpers import _short_type
        long_type = "VeryLongTypeName<WithGeneric>"
        result = _short_type(long_type, max_len=15)
        assert len(result) == 15
        assert result.endswith("…")

    def test_preserves_short_types(self):
        """Preserves types that are already short."""
        from lldb_rust.hexarch.helpers import _short_type
        assert _short_type("i32") == "i32"
        assert _short_type("bool") == "bool"

    def test_user_types_unchanged(self):
        """User types without known prefixes pass through."""
        from lldb_rust.hexarch.helpers import _short_type
        assert _short_type("mymod::MyStruct") == "mymod::MyStruct"


class TestCommandSpec:
    """Tests for CommandSpec dataclass."""

    def test_spec_creation(self):
        """CommandSpec can be created with all fields."""
        from lldb_rust.command_spec import CommandSpec
        spec = CommandSpec(
            name="test",
            description="Test command",
            lldb_equiv="expr {sym}",
            test_setup=["b main", "run"],
            test_sym="x",
            expected_fields=["ptr"],
        )
        assert spec.name == "test"
        assert spec.test_sym == "x"

    def test_format_equiv(self):
        """format_equiv substitutes template variables."""
        from lldb_rust.command_spec import CommandSpec
        spec = CommandSpec(
            name="test",
            description="Test",
            lldb_equiv="memory read -count {len} {ptr}",
            test_setup=[],
            test_sym="x",
            expected_fields=[],
        )
        result = spec.format_equiv(len=10, ptr="0x1234")
        assert result == "memory read -count 10 0x1234"

    def test_rvec_spec_exists(self):
        """RVEC_SPEC is properly defined."""
        from lldb_rust.command_spec import RVEC_SPEC
        assert RVEC_SPEC.name == "rvec"
        assert "ptr" in RVEC_SPEC.expected_fields
        assert "len" in RVEC_SPEC.expected_fields
        assert "cap" in RVEC_SPEC.expected_fields

    def test_command_specs_registry(self):
        """COMMAND_SPECS contains all expected commands."""
        from lldb_rust.command_spec import COMMAND_SPECS
        expected = ["rvec", "rstring", "rstr", "rslice", "rbox", "rstruct", "rvars", "rinspect"]
        for cmd in expected:
            assert cmd in COMMAND_SPECS, f"Missing spec for {cmd}"


class TestFingerprint:
    """Tests for _fingerprint function."""

    def test_same_data_same_fingerprint(self):
        """Identical data produces same fingerprint."""
        from lldb_rust.core.states import _fingerprint
        fp1 = _fingerprint(0x1000, 5, b"hello", 10)
        fp2 = _fingerprint(0x1000, 5, b"hello", 10)
        assert fp1 == fp2

    def test_different_ptr_different_fingerprint(self):
        """Different ptr produces different fingerprint."""
        from lldb_rust.core.states import _fingerprint
        fp1 = _fingerprint(0x1000, 5, b"hello", 10)
        fp2 = _fingerprint(0x2000, 5, b"hello", 10)
        assert fp1 != fp2

    def test_different_len_different_fingerprint(self):
        """Different length produces different fingerprint."""
        from lldb_rust.core.states import _fingerprint
        fp1 = _fingerprint(0x1000, 5, b"hello", 10)
        fp2 = _fingerprint(0x1000, 6, b"hello", 10)
        assert fp1 != fp2

    def test_different_data_different_fingerprint(self):
        """Different data produces different fingerprint."""
        from lldb_rust.core.states import _fingerprint
        fp1 = _fingerprint(0x1000, 5, b"hello", 10)
        fp2 = _fingerprint(0x1000, 5, b"world", 10)
        assert fp1 != fp2

    def test_cap_optional(self):
        """Fingerprint works without cap (for &str, slices)."""
        from lldb_rust.core.states import _fingerprint
        fp = _fingerprint(0x1000, 5, b"hello")
        assert isinstance(fp, int)
