#!/usr/bin/env python3
"""PostToolUse: redact credential-shaped values from a tool's RESULT.

INCIDENT (2026-11-28): Neon's `create_postgres_role` returned a new prod
password in its result, so the value reached the model and the transcript
before anyone could object. guard_tool_input.py now asks the user before such
a call; this hook is the second wall for when a call goes ahead anyway, and for
results nobody predicted (a Bash command that prints a token, an MCP tool that
echoes a connection string).

HOW: Claude Code lets a PostToolUse hook replace what the model sees with
`hookSpecificOutput.updatedToolOutput`, which must match the tool's own output
shape (a mismatch is silently ignored). So the hook walks the original
`tool_response`, redacts every string in place and returns the SAME structure.

WHAT IT CANNOT DO, stated so nobody mistakes it for more:
  • The tool already ran. A credential it created exists on the server.
  • OpenTelemetry / analytics capture the original output before hooks run.
  • The docs do not say whether the on-disk transcript keeps the original.
    Measured 2026-11-28 (Claude Code, Bash tool): a random probe token printed
    by a command occurred 0 times in the session JSONL afterwards — the
    REPLACEMENT is what gets stored. Re-check after a major Claude Code update.

Matched tools (settings.json): Bash, every MCP tool, browser script tools.
Not Read/Grep: a Read of a file you are about to Edit must stay byte-exact, and
the secrets-file reads they would expose are already denied up front.
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import secret_patterns  # noqa: E402


def walk(v, kinds: set[str]):
    if isinstance(v, str):
        out, hits = secret_patterns.redact(v)
        kinds.update(h.kind for h in hits)
        return out
    if isinstance(v, list):
        return [walk(x, kinds) for x in v]
    if isinstance(v, dict):
        return {k: walk(x, kinds) for k, x in v.items()}
    return v


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    resp = data.get("tool_response")
    if resp is None:
        return 0
    kinds: set[str] = set()
    redacted = walk(resp, kinds)
    if not kinds:
        return 0
    note = (
        f"A credential in this tool's output was redacted ({', '.join(sorted(kinds))}). "
        "Do not try to recover it (re-running, reading the source, decoding). If a "
        "value is needed, use the clipboard→file script pattern so it never passes "
        "through the transcript, or ask the user. If the tool CREATED a credential, "
        "tell the user it exists and where, so they can manage or delete it."
    )
    print(json.dumps({
        "systemMessage": f"🔒 Redacted a credential from {data.get('tool_name', 'a tool')}'s output ({', '.join(sorted(kinds))}).",
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "updatedToolOutput": redacted,
            "additionalContext": note,
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
