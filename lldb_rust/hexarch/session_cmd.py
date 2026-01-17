# lldb_rust/hexarch/session_cmd.py
"""Session recording commands - simplified interface.

LLDB-dependent module.

Commands:
    rsave [name]    - save session as .md and .lldb (auto-name if omitted)
    rshow           - show recorded steps
    rclear          - clear recorded steps

Type commands (rvec, rstring, etc.) and navigation commands (rn, rs, rc)
auto-record to the session. Just debug, then rsave.
"""

import datetime
import os

from ..registry import COMMANDS
from ..session import (
    Session, SessionMeta,
    get_session,
    find_project_root, slugify, ensure_session_dir,
)
from ..adapters import get_binary_path, get_relative_binary_path


# ============================================================================
# rsave - Save session (both formats)
# ============================================================================

def _rsave(debugger, command_str, exe_ctx, result, internal_dict):
    """
    rsave [name]

    Save recorded session as both markdown and LLDB script.

    Examples:
        rsave vec-growth    # saves vec-growth.md and vec-growth.lldb
        rsave               # saves session-20260129-122438.md/.lldb
    """
    session = get_session()

    if not session.steps:
        print("No steps recorded. Use rvec, rstring, rn, etc. to record.")
        return

    # Parse name or generate one
    args = command_str.strip()
    if args:
        name = args.split()[0]  # Take first word as name
    else:
        name = "session-%s" % datetime.datetime.now().strftime("%Y%m%d-%H%M%S")

    # Capture project context
    project_root = find_project_root()
    binary_path = get_relative_binary_path(debugger, project_root) if project_root else get_binary_path(debugger)

    # Build metadata
    build_cmd = None
    if project_root and os.path.exists(os.path.join(project_root, 'Cargo.toml')):
        build_cmd = "cargo build"

    meta = SessionMeta(
        title=name,
        build=build_cmd,
        binary=binary_path or "",
        setup=[],
        recorded=datetime.datetime.now().isoformat(),
    )
    session.set_meta(meta)

    # Determine output paths
    slug = slugify(name)
    if project_root:
        session_dir = ensure_session_dir(project_root)
        md_path = os.path.join(session_dir, slug + ".md")
        lldb_path = os.path.join(session_dir, slug + ".lldb")
    else:
        md_path = slug + ".md"
        lldb_path = slug + ".lldb"

    # Write both formats
    with open(md_path, 'w') as f:
        f.write(session.to_markdown())

    with open(lldb_path, 'w') as f:
        f.write(session.to_lldb_script())

    print("Saved %d steps:" % len(session.steps))
    print("  %s" % md_path)
    print("  %s" % lldb_path)


COMMANDS['rsave'] = (_rsave, "session")


# ============================================================================
# rshow - Show recorded steps
# ============================================================================

def _rshow(debugger, command_str, exe_ctx, result, internal_dict):
    """
    rshow

    Show recorded session steps.
    """
    session = get_session()

    if not session.steps:
        print("No steps recorded.")
        print("Commands that record: rvec, rstring, rstr, rbox, rslice, rn, rs, rc, ro")
        return

    print("Session: %d steps" % len(session.steps))
    for i, step in enumerate(session.steps, 1):
        status = "ERR" if step.error else "OK"
        loc = " @ %s" % step.location if step.location else ""
        print("  %d. [%s] %s%s" % (i, status, step.command, loc))


COMMANDS['rshow'] = (_rshow, "session")


# ============================================================================
# rclear - Clear recorded steps
# ============================================================================

def _rclear(debugger, command_str, exe_ctx, result, internal_dict):
    """
    rclear

    Clear recorded session steps.
    """
    session = get_session()
    count = len(session.steps)
    session.clear()
    print("Cleared %d steps" % count)


COMMANDS['rclear'] = (_rclear, "session")
