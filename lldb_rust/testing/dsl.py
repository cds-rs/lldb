# lldb_rust/testing/dsl.py
"""
Test DSL built on `returns` library.

Uses Free Monad pattern: tests are pure descriptions interpreted by runners.
Do-notation via generators makes tests readable.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from typing import (
    TypeVar, Generic, Callable, Generator, Any, Dict, List, Optional, Union
)
from functools import wraps

from returns.result import Result, Success, Failure, safe
from returns.io import IO, IOResult, IOSuccess, IOFailure
from returns.maybe import Maybe, Some, Nothing
from returns.pipeline import flow, pipe
from returns.pointfree import bind, map_


T = TypeVar('T')
E = TypeVar('E')


# ============================================================================
# Mock Value Dispatch
# ============================================================================

def _make_mock_factories():
    """Create mock value factories. Deferred to avoid import cycle."""
    from .parsers import (
        VecOutput, StringOutput, StrOutput, SliceOutput, BoxOutput, StructOutput,
        MemoryOutput, StructField,
    )

    return {
        "memory": lambda: MemoryOutput(address=0x1000, values=[5, 0x1000, 8], raw="mock"),
        "rstring": lambda: StringOutput(ptr=0x1000, len=12, cap=12, content="mock string", raw="mock"),
        "rstruct": lambda: StructOutput(
            type_name="Point", address=0x1000, size=8,
            fields=[StructField("x", "i32", "10"), StructField("y", "i32", "20")],
            raw="mock"
        ),
        "rslice": lambda: SliceOutput(ptr=0x1000, len=3, elem_type="u32", elements=[2, 3, 4], raw="mock"),
        "rstr": lambda: StrOutput(ptr=0x1000, len=11, content="hello world", raw="mock"),
        "rbox": lambda: BoxOutput(ptr=0x1000, inner_type="i32", value=42, raw="mock"),
        "rvec": lambda: VecOutput(ptr=0x1000, len=5, cap=8, raw="mock"),
        "rinspect": lambda: VecOutput(ptr=0x1000, len=5, cap=8, raw="mock"),
    }


def _mock_for_command(command: str) -> Any:
    """Dispatch to appropriate mock factory based on command name (first token)."""
    factories = _make_mock_factories()
    cmd_name = command.split()[0] if command else ""
    if cmd_name in factories:
        return factories[cmd_name]()
    # Default fallback
    from .parsers import VecOutput
    return VecOutput(ptr=0x1000, len=5, cap=8, raw="mock")


# ============================================================================
# Instructions (Free Monad "Operations")
# ============================================================================

@dataclass(frozen=True)
class At:
    """Set breakpoint at function or file:line."""
    location: str

    def __repr__(self) -> str:
        return f"At({self.location!r})"


@dataclass(frozen=True)
class Run:
    """Run the program."""
    args: str = ""

    def __repr__(self) -> str:
        return "Run()" if not self.args else f"Run({self.args!r})"


@dataclass(frozen=True)
class Step:
    """Step execution: 'over', 'into', 'out', 'inst'."""
    kind: str = "over"

    def __repr__(self) -> str:
        return f"Step({self.kind!r})"


@dataclass(frozen=True)
class Continue:
    """Continue execution."""
    def __repr__(self) -> str:
        return "Continue()"


@dataclass(frozen=True)
class Cmd:
    """Execute command, optionally transform output."""
    command: str
    _transform: Optional[Callable[[str], Any]] = field(default=None, repr=False)
    _tag: Optional[str] = field(default=None, repr=False)

    def map(self, fn: Callable[[str], T]) -> 'Cmd':
        """Transform command output: Cmd("rvec v").map(rvec_output)"""
        return Cmd(self.command, fn, self._tag)

    def tag(self, name: str) -> 'Cmd':
        """Tag command for mock matching: Cmd("rvec v").tag("get_vec")"""
        return Cmd(self.command, self._transform, name)

    def __repr__(self) -> str:
        parts = [f"Cmd({self.command!r})"]
        if self._tag:
            parts.append(f".tag({self._tag!r})")
        if self._transform:
            parts.append(".map(...)")
        return "".join(parts)


@dataclass(frozen=True)
class Check:
    """Assert a condition."""
    condition: bool
    message: str = ""

    def __repr__(self) -> str:
        return f"Check(..., {self.message!r})" if self.message else "Check(...)"


@dataclass(frozen=True)
class Log:
    """Log message during test."""
    message: str

    def __repr__(self) -> str:
        return f"Log({self.message!r})"


# Instruction union type
Instruction = Union[At, Run, Step, Continue, Cmd, Check, Log]


# ============================================================================
# Test Results
# ============================================================================

@dataclass
class Passed:
    """Test passed."""
    message: str = ""
    captures: Dict[str, Any] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return True

    def __repr__(self) -> str:
        return f"Passed({self.message!r})" if self.message else "Passed()"


@dataclass
class Failed:
    """Test failed."""
    message: str
    instruction: Optional[Instruction] = None
    output: str = ""

    def __bool__(self) -> bool:
        return False

    def __repr__(self) -> str:
        return f"Failed({self.message!r})"


TestResult = Union[Passed, Failed]


# ============================================================================
# Test Script (Free Monad)
# ============================================================================

@dataclass
class TestScript:
    """
    A test script - generator function yielding instructions.

    This is the "Free" structure that runners interpret.
    """
    name: str
    _gen_fn: Callable[[], Generator[Instruction, Any, TestResult]]
    description: str = ""

    def __call__(self) -> Generator[Instruction, Any, TestResult]:
        """Create fresh generator instance."""
        return self._gen_fn()

    def __repr__(self) -> str:
        return f"TestScript({self.name!r})"


def test(fn: Callable = None, *, name: str = None, description: str = ""):
    """
    Decorator to create test script from generator function.

    Usage:
        @test
        def test_rvec():
            _ = yield At("test_vec")
            _ = yield Run()
            vec = yield Cmd("rvec v").map(rvec_output)
            _ = yield Check(vec.len == 5, "len should be 5")
            return Passed()
    """
    def decorator(gen_fn: Callable) -> TestScript:
        return TestScript(
            name=name or gen_fn.__name__,
            _gen_fn=gen_fn,
            description=description or gen_fn.__doc__ or "",
        )

    if fn is not None:
        return decorator(fn)
    return decorator


# ============================================================================
# Runners (Interpreters)
# ============================================================================

class LLDBRunner:
    """
    Execute test scripts against real LLDB using pexpect.

    Maintains a single interactive LLDB session for the duration of the test.

    Usage:
        runner = LLDBRunner("path/to/binary")
        result = runner.run(test_script)
    """

    def __init__(self, binary: str, timeout: int = 30, debug: bool = False):
        self.binary = binary
        self.timeout = timeout
        self.debug = debug
        self._proc = None
        self._transcript: List[tuple] = []  # (command, output) pairs

    def run(self, script: TestScript) -> TestResult:
        """Interpret and execute test script."""
        import pexpect

        # Reset transcript
        self._transcript = []

        # Start LLDB without loading .lldbinit (to avoid extra prompts)
        self._proc = pexpect.spawn(
            'lldb --no-use-colors -x',
            timeout=self.timeout,
            encoding='utf-8',
            env={'TERM': 'dumb'},
        )
        self._proc.expect(r'\(lldb\)')  # Wait for initial prompt

        # Load lldb_rust commands
        self._proc.sendline('command script import ~/.lldb/lldb_rust_init.py')
        self._proc.expect(r'\(lldb\)')
        _ = self._proc.before

        # Load the target binary
        self._proc.sendline(f'target create "{self.binary}"')
        self._proc.expect(r'\(lldb\)')
        _ = self._proc.before

        gen = script()
        value: Any = None

        try:
            while True:
                instruction = gen.send(value)
                result = self._execute(instruction)

                if isinstance(result, Failure):
                    return Failed(
                        message=str(result.failure()),
                        instruction=instruction,
                        output=self._format_transcript(),
                    )

                value = result.unwrap() if isinstance(result, Success) else result

        except StopIteration as e:
            return e.value if isinstance(e.value, (Passed, Failed)) else Passed()

        except Exception as e:
            return Failed(
                message=f"Runner error: {e}",
                output=self._format_transcript(),
            )

        finally:
            if self._proc:
                try:
                    self._proc.sendline('quit')
                    self._proc.close()
                except Exception:
                    pass
                self._proc = None

    def _format_transcript(self) -> str:
        """Format transcript for error output."""
        lines = ["", "=== LLDB Transcript ==="]
        for cmd, output in self._transcript:
            lines.append(f"(lldb) {cmd}")
            if output:
                lines.append(output)
        lines.append("=== End Transcript ===")
        return '\n'.join(lines)

    def _execute(self, instruction: Instruction) -> Result[Any, str]:
        """Execute single instruction, return Result."""
        match instruction:
            case At(location):
                return self._lldb(f"breakpoint set --name {location}")

            case Run(args):
                return self._lldb(f"run {args}" if args else "run")

            case Step(kind):
                cmds = {
                    "over": "thread step-over",
                    "into": "thread step-in",
                    "out": "thread step-out",
                    "inst": "thread step-inst",
                }
                return self._lldb(cmds.get(kind, "thread step-over"))

            case Continue():
                return self._lldb("continue")

            case Cmd(command, transform):
                result = self._lldb(command)
                if isinstance(result, Failure):
                    return result
                output = result.unwrap()
                if transform:
                    try:
                        return Success(transform(output))
                    except Exception as e:
                        return Failure(f"Parse error: {e}")
                return Success(output)

            case Check(condition, message):
                if not condition:
                    return Failure(message or "Check failed")
                return Success(True)

            case Log(message):
                print(f"[TEST] {message}")
                return Success(None)

            case _:
                return Failure(f"Unknown instruction: {instruction}")

    def _lldb(self, command: str) -> Result[str, str]:
        """Send command to LLDB and return output."""
        import pexpect
        import re as regex

        try:
            self._proc.sendline(command)
            self._proc.expect(r'\(lldb\)', timeout=self.timeout)
            raw_output = self._proc.before

            # Strip ANSI escape codes
            output = regex.sub(r'\x1b\[[0-9;]*[a-zA-Z]', '', raw_output)
            output = regex.sub(r'\x1b\].*?\x07', '', output)  # OSC sequences
            output = output.replace('\r\n', '\n').replace('\r', '\n')

            # Skip past command echo (first line is usually the echoed command)
            lines = output.split('\n')
            if lines and command.split()[0] in lines[0]:
                output = '\n'.join(lines[1:])

            output = output.strip()

            # Record in transcript
            self._transcript.append((command, output))

            if self.debug:
                print(f"[DEBUG] {command} -> {len(output)} chars")

            return Success(output)
        except pexpect.TIMEOUT:
            self._transcript.append((command, "<TIMEOUT>"))
            return Failure(f"LLDB timeout waiting for: {command}")
        except pexpect.EOF:
            self._transcript.append((command, "<EOF>"))
            return Failure("LLDB session ended unexpectedly")
        except Exception as e:
            self._transcript.append((command, f"<ERROR: {e}>"))
            return Failure(str(e))


class ScriptGenerator:
    """
    Generate .lldb script file from test script.

    Usage:
        gen = ScriptGenerator()
        content = gen.run(test_script)
        gen.write(test_script, "test.lldb")
    """

    def run(self, script: TestScript) -> str:
        """Generate LLDB script content."""
        gen = script()
        lines = [
            f"# Generated from: {script.name}",
            f"# {script.description}" if script.description else "",
            "",
        ]

        value: Any = None
        try:
            while True:
                instruction = gen.send(value)
                lines.extend(self._to_lldb(instruction))
                value = self._mock_value(instruction)  # Provide mock values

        except StopIteration:
            pass

        lines.extend(["", "quit"])
        return '\n'.join(line for line in lines if line is not None)

    def _mock_value(self, instruction: Instruction) -> Any:
        """Return mock value so generator can continue."""
        if isinstance(instruction, Cmd) and instruction._transform:
            return _mock_for_command(instruction.command)
        if isinstance(instruction, Cmd):
            return "mock output"
        return None

    def _to_lldb(self, instruction: Instruction) -> List[str]:
        """Convert instruction to LLDB commands."""
        match instruction:
            case At(location):
                if ':' in location:
                    file, line = location.rsplit(':', 1)
                    return [f"breakpoint set --file {file} --line {line}"]
                return [f"breakpoint set --name {location}"]

            case Run(args):
                return [f"run {args}" if args else "run"]

            case Step(kind):
                cmds = {"over": "n", "into": "s", "out": "finish", "inst": "ni"}
                return [cmds.get(kind, "n")]

            case Continue():
                return ["continue"]

            case Cmd(command, _):
                return [command]

            case Check(_, message):
                return [f"script print('CHECK: {message}')"] if message else []

            case Log(message):
                return [f"script print('[LOG] {message}')"]

            case _:
                return [f"# Unknown: {instruction}"]

    def write(self, script: TestScript, path: str) -> str:
        """Generate and write to file."""
        content = self.run(script)
        with open(path, 'w') as f:
            f.write(content)
        return path


class MockRunner:
    """
    Run tests with canned responses.

    Supports three matching modes:
    1. Tag-based (preferred): Cmd("...").tag("name") matches responses["name"]
    2. Exact match: responses["rvec v"] matches Cmd("rvec v") exactly
    3. Fallback pattern: substring match (deprecated, use tags instead)

    Usage:
        # Tag-based (recommended)
        runner = MockRunner({"get_vec": "ptr=0x1000 len=5"})
        # In test: yield Cmd("rvec v").tag("get_vec")

        # Exact match
        runner = MockRunner({"rvec v": "..."}, match="exact")

        # Sequence (ordered responses)
        runner = MockRunner.sequence(["resp1", "resp2", "resp3"])
    """

    def __init__(
        self,
        responses: Dict[str, str],
        match: str = "tag_or_exact"  # "tag_or_exact", "exact", "substring"
    ):
        self.responses = responses
        self.match = match
        self._sequence_idx = 0

    @classmethod
    def sequence(cls, responses: List[str]) -> 'MockRunner':
        """Create runner with ordered responses (matched by execution order)."""
        runner = cls({})
        runner._sequence = responses
        runner._sequence_idx = 0
        runner.match = "sequence"
        return runner

    def run(self, script: TestScript) -> TestResult:
        """Execute with mock responses."""
        gen = script()
        value: Any = None
        self._sequence_idx = 0  # Reset for each run

        try:
            while True:
                instruction = gen.send(value)
                value = self._execute(instruction)

        except StopIteration as e:
            return e.value if isinstance(e.value, (Passed, Failed)) else Passed()

        except AssertionError as e:
            return Failed(str(e))

    def _execute(self, instruction: Instruction) -> Any:
        """Execute instruction with mock."""
        match instruction:
            case Cmd(command, transform, tag):
                output = self._find_response(command, tag)
                return transform(output) if transform else output

            case Check(condition, message):
                if not condition:
                    raise AssertionError(message or "Check failed")
                return True

            case _:
                return None

    def _find_response(self, command: str, tag: Optional[str]) -> str:
        """Find matching mock response."""
        # Sequence mode: return next in order
        if self.match == "sequence":
            if self._sequence_idx < len(self._sequence):
                resp = self._sequence[self._sequence_idx]
                self._sequence_idx += 1
                return resp
            return f"MOCK[{self._sequence_idx}]: {command}"

        # Tag-based: try tag first
        if tag and tag in self.responses:
            return self.responses[tag]

        # Exact match
        if command in self.responses:
            return self.responses[command]

        # Substring match (fallback, discouraged)
        if self.match == "substring":
            for pattern, response in self.responses.items():
                if pattern in command:
                    return response

        return f"MOCK: {command}"


class DryRunner:
    """
    Validate test structure without execution.

    Usage:
        result = DryRunner().run(test_script)
    """

    def run(self, script: TestScript) -> TestResult:
        """Validate test script."""
        gen = script()
        instructions: List[Instruction] = []

        try:
            value: Any = None
            while True:
                instruction = gen.send(value)
                instructions.append(instruction)
                value = self._mock_value(instruction)

        except StopIteration:
            return Passed(
                message=f"Valid: {len(instructions)} instructions",
                captures={"instructions": instructions},
            )

        except Exception as e:
            return Failed(f"Invalid: {e}")

    def _mock_value(self, instruction: Instruction) -> Any:
        """Return mock value for instruction type."""
        if isinstance(instruction, Cmd) and instruction._transform:
            return _mock_for_command(instruction.command)
        if isinstance(instruction, Cmd):
            return "mock output"
        return None
