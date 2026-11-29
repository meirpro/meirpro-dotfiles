"""Where a credential goes instead of the transcript: a private file, and the
user's clipboard.

WHY (2026-11-29, the user's call after the 2026-11-28 incident): asking before
every secret-returning MCP call was friction with no payoff. What the user
wants is the value IN HAND, never on screen: "put it on my clipboard, i have a
clipboard manager … then the agent should let me know it's on there and where
to use it. If it needs to be piped somewhere else, that's fine, as long as it's
not shown." And for a credential the user pastes on purpose, the agent should
be able to work out where it belongs by comparing it with a script, without
ever looking at it.

So every secret the guards catch (a tool result, a pasted message) is:
  • written to `~/.claude/state/secrets/<session>/<n>-<kind>` (dir 700, file
    600), so a Write-tool script can read it, compare it, or move it where it
    belongs (`pbcopy < <file>` also works: nothing is displayed);
  • copied to the clipboard, when it came from a TOOL RESULT (a pasted value
    is already on the user's clipboard). Each value once per session, and at
    most MAX_CLIP values per result, so a noisy log cannot flood it.

The model is told the PATH and a safe label (`postgresql://user@host`, or the
first 4 characters and the length), never the value. guard_tool_input.py
refuses a Read of the vault and a shell command that would display a file in
it; guard_tool_output.py would redact the value again if it printed anyway.

Files are deleted after RETENTION_H hours (pruned on every write). They hold
nothing the session transcript did not already hold before redaction.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import time

# Tests point both at a scratch dir / switch the clipboard off.
ROOT = os.environ.get("CLAUDE_SECRET_VAULT") or os.path.expanduser("~/.claude/state/secrets")
CLIPBOARD = os.environ.get("CLAUDE_SECRET_CLIPBOARD", "1") != "0"
RETENTION_H = 24
MAX_CLIP = 3


def _safe(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", s or "unknown")[:80]


def prune(now: float | None = None) -> None:
    now = now or time.time()
    try:
        for d in os.listdir(ROOT):
            p = os.path.join(ROOT, d)
            if os.path.isdir(p) and now - os.path.getmtime(p) > RETENTION_H * 3600:
                shutil.rmtree(p, ignore_errors=True)
    except OSError:
        pass


def stash(session_id: str, kind: str, value: str) -> tuple[str, bool]:
    """Write `value` to the session's vault. Returns (path, is_new)."""
    d = os.path.join(ROOT, _safe(session_id))
    os.makedirs(d, mode=0o700, exist_ok=True)
    os.chmod(ROOT, 0o700)
    digest = hashlib.sha256(value.encode()).hexdigest()[:12]
    for f in os.listdir(d):
        if f.endswith(f"-{digest}"):
            return os.path.join(d, f), False
    n = len(os.listdir(d)) + 1
    path = os.path.join(d, f"{n}-{_safe(kind)}-{digest}")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(value)
    prune()
    return path, True


def to_clipboard(value: str) -> bool:
    """pbcopy via STDIN (never argv, which `ps` shows). False off macOS."""
    exe = shutil.which("pbcopy")
    if not exe or not CLIPBOARD:
        return False
    try:
        subprocess.run([exe], input=value, text=True, timeout=5, check=True)
        return True
    except (OSError, subprocess.SubprocessError):
        return False
