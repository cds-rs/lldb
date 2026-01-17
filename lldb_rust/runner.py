#!/usr/bin/env python3
"""
rsession - Run recorded LLDB debug sessions

Usage:
    rsession run <session.md> [--batch]  Run a session (interactive by default)
    rsession list [dir]                  List sessions in .debug/sessions/
    rsession view <session.md>           View session output (no LLDB)

Sessions are markdown files with YAML frontmatter containing:
    title: Session title
    build: Optional build command (e.g., "cargo build")
    binary: Path to binary (relative to project root)
    setup: List of LLDB commands to run before session

Example session file:
    ---
    title: Investigating Vec reallocation
    build: cargo build
    binary: target/debug/my_crate
    setup:
      - breakpoint set --name test_vec
      - run
    recorded: 2024-01-27T10:30:00Z
    ---

    ## Step 1: `rvec v`

    **Why:** Inspect Vec<T> to see pointer, length, capacity...

    **Output:**
    ```
    v: Vec<i32> ptr=0x600000004000 len=5 cap=8
    [1, 2, 3, 4, 5]
    ```
"""

import argparse
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from typing import List, Optional, Tuple


@dataclass
class SessionStep:
    """A single step from a parsed session file."""
    command: str
    why: str
    output: str


@dataclass
class SessionMeta:
    """Metadata from session YAML frontmatter."""
    title: str
    build: Optional[str]
    binary: str
    setup: List[str]
    recorded: str


def parse_session(path: str) -> Tuple[SessionMeta, List[SessionStep]]:
    """
    Parse a session markdown file.

    Returns (meta, steps) tuple.
    """
    import yaml

    with open(path, 'r') as f:
        content = f.read()

    # Extract YAML frontmatter
    meta_match = re.match(r'^---\n(.*?)\n---\n', content, re.DOTALL)
    if not meta_match:
        raise ValueError("No YAML frontmatter found in %s" % path)

    yaml_text = meta_match.group(1)
    body = content[meta_match.end():]

    # Parse YAML
    data = yaml.safe_load(yaml_text)
    meta = SessionMeta(
        title=data.get('title', 'Debug Session'),
        build=data.get('build'),
        binary=data.get('binary', ''),
        setup=data.get('setup', []),
        recorded=data.get('recorded', ''),
    )

    # Parse steps from markdown body
    steps = []
    step_pattern = re.compile(
        r'## Step \d+: `([^`]+)`\s*'
        r'(?:\*\*Why:\*\* ([^\n]*)\n)?'
        r'(?:.*?\*\*Output:\*\*\s*```\n(.*?)```)?',
        re.DOTALL
    )

    for match in step_pattern.finditer(body):
        command = match.group(1).strip()
        why = (match.group(2) or '').strip()
        output = (match.group(3) or '').strip()
        steps.append(SessionStep(command=command, why=why, output=output))

    return meta, steps


def find_project_root(start_dir: Optional[str] = None) -> Optional[str]:
    """Walk up from start_dir (or cwd) looking for Cargo.toml."""
    current = start_dir or os.getcwd()
    while True:
        cargo_path = os.path.join(current, 'Cargo.toml')
        if os.path.isfile(cargo_path):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def resolve_binary_path(binary: str, session_dir: str) -> str:
    """Resolve binary path relative to session file or project root."""
    # If absolute, use as-is
    if os.path.isabs(binary):
        return binary

    # Try relative to session file's directory
    session_parent = os.path.dirname(os.path.abspath(session_dir))
    candidate = os.path.join(session_parent, binary)
    if os.path.isfile(candidate):
        return candidate

    # Try relative to project root (walking up from session file)
    project_root = find_project_root(session_parent)
    if project_root:
        candidate = os.path.join(project_root, binary)
        if os.path.isfile(candidate):
            return candidate

    # Try relative to cwd
    if os.path.isfile(binary):
        return os.path.abspath(binary)

    return binary  # Return as-is, let LLDB error


def run_session(session_path: str, interactive: bool = True):
    """
    Run a recorded debug session by spawning LLDB as a subprocess.

    Args:
        session_path: Path to session markdown file
        interactive: If True, step through interactively; if False, run all steps
    """
    import tempfile

    # Parse session
    meta, steps = parse_session(session_path)
    session_dir = os.path.dirname(os.path.abspath(session_path))

    print("=" * 60)
    print("Session: %s" % meta.title)
    print("=" * 60)

    # Run build command if specified
    if meta.build:
        project_root = find_project_root(session_dir)
        if project_root:
            print("\nBuilding: %s" % meta.build)
            result = subprocess.run(
                meta.build,
                shell=True,
                cwd=project_root,
            )
            if result.returncode != 0:
                print("Build failed with code %d" % result.returncode)
                sys.exit(1)
            print()

    # Resolve binary path
    binary_path = resolve_binary_path(meta.binary, session_path)
    if not os.path.isfile(binary_path):
        print("Error: Binary not found: %s" % binary_path)
        sys.exit(1)

    print("Loading: %s" % binary_path)

    # Generate LLDB script
    # Note: lldb_rust commands are loaded via user's .lldbinit, no need to import again
    script_lines = [
        "# Auto-generated session script",
    ]

    # Add setup commands
    for cmd in meta.setup:
        script_lines.append(cmd)

    if interactive:
        # Interactive mode: run setup, then show instructions and drop to prompt
        script_lines.append("")
        script_lines.append("script print('\\n' + '-'*60)")
        script_lines.append("script print('Session: %s')" % meta.title.replace("'", "\\'"))
        script_lines.append("script print('-'*60)")
        script_lines.append("script print('\\nSession steps:')")
        for i, step in enumerate(steps, 1):
            cmd_escaped = step.command.replace("'", "\\'")
            script_lines.append("script print('  %d. %s')" % (i, cmd_escaped))
        script_lines.append("script print('\\nRun commands manually or use: rsession view <file> to see expected output')")
        script_lines.append("script print('')")
    else:
        # Batch mode: run all commands
        script_lines.append("")
        for i, step in enumerate(steps, 1):
            script_lines.append("# Step %d: %s" % (i, step.why if step.why else ""))
            script_lines.append(step.command)

    # Write script to temp file
    with tempfile.NamedTemporaryFile(mode='w', suffix='.lldb', delete=False) as f:
        f.write("\n".join(script_lines))
        script_path = f.name

    try:
        # Run LLDB with the script
        lldb_args = ['lldb', '-s', script_path, binary_path]

        if interactive:
            # Interactive: let LLDB take over the terminal
            print("\nStarting LLDB...\n")
            subprocess.run(lldb_args)
        else:
            # Batch: run and capture output
            print("\nRunning session...\n")
            subprocess.run(lldb_args + ['--batch'])
    finally:
        # Clean up temp script
        os.unlink(script_path)


def list_sessions(directory: Optional[str] = None):
    """List session files in directory."""
    if directory:
        session_dir = directory
    else:
        # Look for .debug/sessions in current project
        project_root = find_project_root()
        if project_root:
            session_dir = os.path.join(project_root, '.debug', 'sessions')
        else:
            session_dir = '.'

    if not os.path.isdir(session_dir):
        print("No sessions directory found at %s" % session_dir)
        return

    files = sorted([f for f in os.listdir(session_dir) if f.endswith('.md')])

    if not files:
        print("No session files found in %s" % session_dir)
        return

    print("Sessions in %s:" % session_dir)
    print()

    for f in files:
        path = os.path.join(session_dir, f)
        try:
            meta, steps = parse_session(path)
            print("  %s" % f)
            print("    Title: %s" % meta.title)
            print("    Steps: %d" % len(steps))
            if meta.recorded:
                print("    Recorded: %s" % meta.recorded[:10])  # Just date
            print()
        except Exception as e:
            print("  %s (parse error: %s)" % (f, e))


def view_session(session_path: str):
    """View session output without running LLDB."""
    meta, steps = parse_session(session_path)

    print("=" * 60)
    print("Session: %s" % meta.title)
    if meta.recorded:
        print("Recorded: %s" % meta.recorded)
    print("Binary: %s" % meta.binary)
    if meta.build:
        print("Build: %s" % meta.build)
    print("=" * 60)
    print()

    if meta.setup:
        print("Setup:")
        for cmd in meta.setup:
            print("  %s" % cmd)
        print()

    for i, step in enumerate(steps, 1):
        print("--- Step %d: %s ---" % (i, step.command))
        if step.why:
            print("Why: %s" % step.why)
        if step.output:
            print()
            print(step.output)
        print()


def main():
    parser = argparse.ArgumentParser(
        description='Run recorded LLDB debug sessions',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )
    subparsers = parser.add_subparsers(dest='command', help='Commands')

    # run command
    run_parser = subparsers.add_parser('run', help='Run a session file')
    run_parser.add_argument('session', help='Path to session markdown file')
    run_parser.add_argument('--batch', '-b', action='store_true',
                           help='Run all steps without interaction')

    # list command
    list_parser = subparsers.add_parser('list', help='List session files')
    list_parser.add_argument('directory', nargs='?', help='Directory to list')

    # view command
    view_parser = subparsers.add_parser('view', help='View session without running')
    view_parser.add_argument('session', help='Path to session markdown file')

    args = parser.parse_args()

    if args.command == 'run':
        run_session(args.session, interactive=not args.batch)
    elif args.command == 'list':
        list_sessions(args.directory)
    elif args.command == 'view':
        view_session(args.session)
    else:
        parser.print_help()


if __name__ == '__main__':
    main()
