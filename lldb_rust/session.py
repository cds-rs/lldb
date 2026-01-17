# lldb_rust/session.py
"""Session management for literate debugging.

Records debug sessions as structured data that can be exported
to markdown or LLDB scripts for documentation and reproducibility.
"""

from dataclasses import dataclass, field
from typing import Callable, Any, Optional, List
import time

from .result import Result


# ============================================================================
# Data Classes
# ============================================================================

@dataclass
class Step:
    """A single recorded operation in a debug session."""
    command: str           # e.g., "rvec victor"
    why: str               # commentary - why we're doing this
    lldb_equiv: str        # pure LLDB equivalent
    output: str            # command output
    error: Optional[str]   # error if failed
    location: str = ""     # source location (file:line) when step was taken
    source_context: str = ""  # source code snippet around current line
    timestamp: float = field(default_factory=time.time)


@dataclass
class SessionMeta:
    """Metadata for a project-attached debug session."""
    title: str                    # Human-readable session name
    build: Optional[str]          # Build command (e.g., "cargo build")
    binary: str                   # Path to binary (relative to project root)
    setup: List[str]              # LLDB commands to run before session
    recorded: str                 # ISO timestamp when recorded

    def to_yaml(self) -> str:
        """Serialize to YAML frontmatter (no external dependencies)."""
        lines = ["title: %s" % self.title]
        if self.build:
            lines.append("build: %s" % self.build)
        lines.append("binary: %s" % self.binary)
        if self.setup:
            lines.append("setup:")
            for cmd in self.setup:
                lines.append("  - %s" % cmd)
        lines.append("recorded: %s" % self.recorded)
        return "\n".join(lines)

    @classmethod
    def from_yaml(cls, text: str) -> 'SessionMeta':
        """Parse from YAML frontmatter (requires pyyaml)."""
        import yaml
        data = yaml.safe_load(text)
        return cls(
            title=data.get('title', 'Debug Session'),
            build=data.get('build'),
            binary=data.get('binary', ''),
            setup=data.get('setup', []),
            recorded=data.get('recorded', ''),
        )


# ============================================================================
# Session Class
# ============================================================================

class Session:
    """
    Accumulates debug session steps for export.

    Example:
        session = Session("Investigating memory leak")
        session.record("rvec v",
            why="Inspect Vec to see current length and capacity",
            lldb_equiv="expr ((uintptr_t*)&v)[0..3]",
            output="v: Vec<i32> ptr=0x... len=5 cap=8")

        print(session.to_markdown())
    """

    def __init__(self, title: str = "Debug Session"):
        self.title = title
        self.steps: List[Step] = []
        self._start_time: Optional[float] = None
        self.meta: Optional[SessionMeta] = None

    def start(self) -> 'Session':
        """Mark session start time."""
        self._start_time = time.time()
        return self

    def set_meta(self, meta: SessionMeta) -> 'Session':
        """Set session metadata."""
        self.meta = meta
        self.title = meta.title
        return self

    def record(
        self,
        command: str,
        why: str = "",
        lldb_equiv: str = "",
        output: str = "",
        error: Optional[str] = None,
        location: str = "",
        source_context: str = "",
    ) -> 'Session':
        """Record a step. Returns self for chaining."""
        self.steps.append(Step(
            command=command,
            why=why,
            lldb_equiv=lldb_equiv,
            output=output,
            error=error,
            location=location,
            source_context=source_context,
        ))
        return self

    def record_result(
        self,
        command: str,
        result: Result,
        why: str = "",
        lldb_equiv: str = "",
        output_fn: Callable[[Any], str] = str,
    ) -> Result:
        """Record from a Result, returns the Result for chaining."""
        if result.is_ok():
            self.record(command, why, lldb_equiv, output_fn(result.value))
        else:
            self.record(command, why, lldb_equiv, "", result.error)
        return result

    def to_markdown(self) -> str:
        """Export session as markdown with YAML frontmatter."""
        lines = []

        if self.meta:
            lines.extend(["---", self.meta.to_yaml().rstrip(), "---", ""])

        for i, step in enumerate(self.steps, 1):
            lines.append("## Step %d: `%s`" % (i, step.command))
            if step.location:
                lines.append("*at %s*" % step.location)
            lines.append("")

            if step.source_context:
                lines.extend(["```rust", step.source_context.rstrip(), "```", ""])

            if step.why:
                lines.extend(["**Why:** %s" % step.why, ""])

            if step.output:
                lines.extend(["**Output:**", "```", step.output, "```", ""])

            if step.error:
                lines.extend(["**Error:** `%s`" % step.error, ""])

            if step.lldb_equiv:
                lines.extend([
                    "<details>",
                    "<summary>LLDB equivalent</summary>",
                    "", "```", step.lldb_equiv, "```",
                    "</details>", ""
                ])

        return "\n".join(lines)

    def to_lldb_script(self) -> str:
        """Export as reproducible LLDB script."""
        lines = ["# %s" % self.title]
        for step in self.steps:
            if step.why:
                lines.append("# %s" % step.why)
            lines.append(step.command)
        return "\n".join(lines)

    def clear(self) -> 'Session':
        """Clear recorded steps."""
        self.steps = []
        return self


# ============================================================================
# Global Session Management
# ============================================================================

_SESSION: Optional[Session] = None


def get_session() -> Session:
    """Get or create the global session."""
    global _SESSION
    if _SESSION is None:
        _SESSION = Session()
    return _SESSION


def reset_session(title: str = "Debug Session") -> Session:
    """Reset the global session with a new title."""
    global _SESSION
    _SESSION = Session(title).start()
    return _SESSION


# ============================================================================
# Project Helpers (no LLDB dependency)
# ============================================================================

def find_project_root(start_dir: Optional[str] = None) -> Optional[str]:
    """Walk up from start_dir (or cwd) looking for Cargo.toml."""
    import os
    current = start_dir or os.getcwd()
    while True:
        if os.path.isfile(os.path.join(current, 'Cargo.toml')):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def slugify(title: str) -> str:
    """Convert title to URL-safe slug."""
    import re
    slug = title.lower()
    slug = re.sub(r'[^a-z0-9\s-]', '', slug)
    slug = re.sub(r'[\s_]+', '-', slug)
    slug = re.sub(r'-+', '-', slug)
    return slug.strip('-')[:50]


def ensure_session_dir(project_root: str) -> str:
    """Ensure .debug/sessions/ directory exists. Returns path."""
    import os
    session_dir = os.path.join(project_root, '.debug', 'sessions')
    os.makedirs(session_dir, exist_ok=True)
    return session_dir
