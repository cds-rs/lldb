# lldb_rust/ports.py
"""Port interfaces (abstractions) for the hexagonal architecture.

Ports define what we need from a debugger without depending on any
specific debugger implementation. Adapters implement these protocols.
"""

from typing import Optional, Tuple, Protocol, runtime_checkable, TYPE_CHECKING
from dataclasses import dataclass

if TYPE_CHECKING:
    from .result import Result


# ============================================================================
# Value Port
# ============================================================================

@runtime_checkable
class Value(Protocol):
    """Port: abstract debugger value.

    Represents a value in the debugged program. Implementations wrap
    debugger-specific value types (e.g., LLDB's SBValue).
    """

    def type_name(self) -> str:
        """Get the type name of this value."""
        ...

    def address(self) -> int:
        """Get the memory address of this value."""
        ...

    def byte_size(self) -> int:
        """Get the size in bytes of this value."""
        ...

    def child_at_path(self, path: str) -> Optional['Value']:
        """Navigate to a child value using expression path."""
        ...

    def child_value(self, name: str) -> Optional[int]:
        """Get numeric value of a child field."""
        ...

    def get_vec_fields(self) -> Optional[Tuple[int, int, int]]:
        """Extract Vec (ptr, len, cap) using debugger type info."""
        ...

    def get_string_fields(self) -> Optional[Tuple[int, int, int]]:
        """Extract String (ptr, len, cap) using debugger type info."""
        ...

    def get_slice_fields(self) -> Optional[Tuple[int, int]]:
        """Extract slice/&str (ptr, len) using debugger type info."""
        ...


# ============================================================================
# DebugContext Port
# ============================================================================

@runtime_checkable
class DebugContext(Protocol):
    """Port: abstract debugger execution context.

    Provides access to the debugged program's state: evaluating expressions,
    reading memory, etc. Implementations wrap debugger-specific contexts.
    """

    def eval(self, expr: str) -> Value:
        """Evaluate an expression and return the resulting Value."""
        ...

    def read_bytes(self, addr: int, size: int) -> bytes:
        """Read raw bytes from memory at the given address."""
        ...

    def read_u64(self, addr: int) -> int:
        """Read a 64-bit unsigned integer from memory."""
        ...

    def read_ptr(self, addr: int) -> int:
        """Read a pointer-sized value from memory."""
        ...

    def address_of(self, expr: str) -> int:
        """Get the address of an expression."""
        ...

    def looks_like_ptr(self, addr: int) -> bool:
        """Heuristic check if an address looks like a valid pointer."""
        ...


# ============================================================================
# CommandExecutor Port
# ============================================================================

@dataclass
class CommandResult:
    """Result of executing a debugger command."""
    output: str
    error: Optional[str] = None
    location: Optional[str] = None  # file:line after execution


class CommandExecutor(Protocol):
    """Port: abstract command execution.

    Executes debugger commands and returns results. Some commands
    (process control) may need special handling in implementations.
    """

    # Commands that typically require special handling (process control)
    PROCESS_CONTROL: dict = {
        'n': 'step_over', 'next': 'step_over',
        's': 'step_into', 'step': 'step_into',
        'ni': 'step_over_inst', 'si': 'step_into_inst',
        'c': 'continue', 'continue': 'continue',
        'finish': 'step_out',
    }

    def execute(self, cmd: str) -> 'Result[CommandResult]':
        """Execute a debugger command, return result."""
        ...

    def get_location(self) -> Optional[str]:
        """Get current source location (file:line)."""
        ...

    def is_process_control(self, cmd: str) -> bool:
        """Check if command is a process control command."""
        cmd_base = cmd.split()[0] if cmd.split() else ""
        return cmd_base in self.PROCESS_CONTROL
