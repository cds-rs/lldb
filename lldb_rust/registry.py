# lldb_rust/registry.py
"""Declarative registration for LLDB exports.

Decorators mark functions for export at module level in lldb_rust_init.py:

  @lldb_command("name")  - User-invocable commands (registered with LLDB)
  @lldb_callback("name") - Internal callbacks (exported but not registered)

Usage:
    @lldb_command("rup", category="navigation")
    def rup(debugger, command, exe_ctx, result, internal_dict):
        '''rup [n] - Step out to user code.'''
        ...

    @lldb_callback("rwatch_hit")
    def rwatch_hit(wp_id: int):
        '''Called by LLDB when watchpoint triggers.'''
        ...

Functions are auto-discovered when their modules are imported.
"""

from typing import Callable, Dict, Optional

# Global registry: name -> (function, category)
COMMANDS: Dict[str, tuple] = {}

# Callbacks (not commands, but need module-level access for LLDB)
CALLBACKS: Dict[str, Callable] = {}


def lldb_command(name: str, category: str = "general"):
    """Decorator to register an LLDB command."""
    def decorator(func: Callable) -> Callable:
        COMMANDS[name] = (func, category)
        return func
    return decorator


def lldb_callback(name: str):
    """Decorator to register a callback (not a command, but needs export)."""
    def decorator(func: Callable) -> Callable:
        CALLBACKS[name] = func
        return func
    return decorator


def get_commands() -> Dict[str, Callable]:
    """Get all registered commands as {name: func}."""
    return {name: func for name, (func, _) in COMMANDS.items()}


def get_commands_by_category() -> Dict[str, Dict[str, Callable]]:
    """Get commands grouped by category."""
    result: Dict[str, Dict[str, Callable]] = {}
    for name, (func, category) in COMMANDS.items():
        result.setdefault(category, {})[name] = func
    return result
