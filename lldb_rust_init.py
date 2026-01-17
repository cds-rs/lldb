# Bootstrap script for LLDB to load lldb_rust package
# This file is imported via "command script import" in .lldbinit

import sys
from os.path import expanduser

sys.path.insert(0, expanduser('~/.lldb'))

# Import registry first
from lldb_rust.registry import get_commands, CALLBACKS

# Import all command modules to trigger registration
import lldb_rust.commands.memory
import lldb_rust.commands.trace
import lldb_rust.commands.explore
import lldb_rust.hexarch.type_commands
import lldb_rust.hexarch.session_cmd
import lldb_rust.hexarch.helpers
import lldb_rust.hexarch.watchpoints


def __lldb_init_module(debugger, internal_dict):
    commands = get_commands()

    # Export commands and callbacks at module level for LLDB
    for name, func in commands.items():
        globals()[name] = func
    for name, func in CALLBACKS.items():
        globals()[name] = func

    # Register commands with LLDB
    for name in commands:
        debugger.HandleCommand(
            'command script add -f lldb_rust_init.%s %s' % (name, name)
        )

    # Alias
    debugger.HandleCommand('command alias mems memory read -f s')

    print("lldb_rust: %d commands (hexagonal)" % len(commands))
