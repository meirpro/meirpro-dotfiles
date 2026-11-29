"""One JSONL line per guard firing, so a rule's cost can be MEASURED at its
review date instead of guessed (guard_report.py reads it).

Logged: time, which check, tool name, a short kind, a file extension. Never a
command, a path, a value or a project name: the log is local, but it should be
safe to paste into a chat when reviewing.
"""

from __future__ import annotations

import json
import os
import time

PATH = os.environ.get("CLAUDE_GUARD_LOG") or os.path.expanduser("~/.claude/state/guard-log.jsonl")


def log(check: str, tool: str, **fields: str) -> None:
    try:
        os.makedirs(os.path.dirname(PATH), exist_ok=True)
        with open(PATH, "a") as fh:
            fh.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "check": check, "tool": tool, **fields}) + "\n")
    except OSError:
        pass
