# lldb_rust/testing - Test DSL built on `returns` library
"""
Test DSL using Free Monad pattern with do-notation via `returns` library.

Example:
    from lldb_rust.testing import test, At, Run, Cmd, Check, Passed
    from lldb_rust.testing import rvec_output, memory_read
    from returns.result import safe

    @test
    def test_rvec():
        _   = yield At("test_vec")
        _   = yield Run()
        vec = yield Cmd("rvec v").map(rvec_output)
        _   = yield Check(vec.len == 5, "len should be 5")
        mem = yield Cmd("memory read -count 3 -size 8 &v").map(memory_read)
        _   = yield Check(vec.ptr in mem.values, "ptr should match raw memory")
        return Passed()

    # Run with different interpreters
    result = LLDBRunner(binary).run(test_rvec)
    script = ScriptGenerator().run(test_rvec)
"""

from .dsl import (
    # Core DSL
    test, TestScript,
    # Instructions
    At, Run, Cmd, Check, Step, Continue, Log,
    # Results
    Passed, Failed, TestResult,
    # Runners
    LLDBRunner, ScriptGenerator, MockRunner, DryRunner,
)

from .parsers import (
    rvec_output, rstring_output, rstr_output, rslice_output, rbox_output, rstruct_output,
    memory_read, field, contains, matches,
    VecOutput, StringOutput, StrOutput, SliceOutput, BoxOutput, StructOutput, StructField,
    MemoryOutput,
    # Normalization for equivalence testing
    wrap, wrap_memory_as_vec, wrap_memory_as_string, wrap_memory_as_slice, wrap_memory_as_str,
)

__all__ = [
    # DSL
    'test', 'TestScript',
    # Instructions
    'At', 'Run', 'Cmd', 'Check', 'Step', 'Continue', 'Log',
    # Results
    'Passed', 'Failed', 'TestResult',
    # Runners
    'LLDBRunner', 'ScriptGenerator', 'MockRunner', 'DryRunner',
    # Parsers
    'rvec_output', 'rstring_output', 'rstr_output', 'rslice_output', 'rbox_output', 'rstruct_output',
    'memory_read', 'field', 'contains', 'matches',
    'VecOutput', 'StringOutput', 'StrOutput', 'SliceOutput', 'BoxOutput', 'StructOutput', 'StructField',
    'MemoryOutput',
    # Normalization
    'wrap', 'wrap_memory_as_vec', 'wrap_memory_as_string', 'wrap_memory_as_slice', 'wrap_memory_as_str',
]
