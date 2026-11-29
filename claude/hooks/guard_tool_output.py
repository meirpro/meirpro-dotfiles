#!/usr/bin/env python3
"""PostToolUse: a credential in a tool's RESULT goes to the user's clipboard
and a private file, and the model sees only a redacted copy and a label.

INCIDENT (2026-11-28): Neon's `create_postgres_role` returned a new prod
password in its result, so the value reached the model and the transcript.

WHAT THE USER WANTS (2026-11-29): no permission prompt before such a call.
The value should land on THEIR clipboard (they run a clipboard manager), the
agent should say it is there and where to paste it, and any script may pipe it
onward as long as nothing displays it. So for each credential found:
  1. the model's copy is redacted (`updatedToolOutput`, same shape as the
     original: a mismatch is silently ignored);
  2. the real value is saved in the session vault (secret_vault.py) and copied
     to the clipboard, each value once per session;
  3. `additionalContext` gives the model the vault path and a safe label
     (`postgresql://user@host`), and tells it to tell the user.

WHAT IT CANNOT DO, stated so nobody mistakes it for more:
  • OpenTelemetry / analytics capture the original output before hooks run.
  • The docs do not say whether the on-disk transcript keeps the original.
    Measured 2026-11-28 (Claude Code, Bash tool): a random probe token printed
    by a command occurred 0 times in the session JSONL afterwards: the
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
import guard_log  # noqa: E402
import secret_patterns  # noqa: E402
import secret_vault  # noqa: E402


def walk(v, kinds: set[str], found: list[secret_patterns.Secret]):
    if isinstance(v, str):
        out, hits = secret_patterns.redact(v)
        if hits:
            kinds.update(h.kind for h in hits)
            found.extend(secret_patterns.extract(v))
        return out
    if isinstance(v, list):
        return [walk(x, kinds, found) for x in v]
    if isinstance(v, dict):
        return {k: walk(x, kinds, found) for k, x in v.items()}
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
    found: list[secret_patterns.Secret] = []
    redacted = walk(resp, kinds, found)
    if not kinds:
        return 0
    tool = data.get("tool_name", "a tool")

    # A tool result is often a JSON string that holds the URL AND its password
    # as separate fields: keep the URL, drop a bare value it already contains.
    urls = [s for s in found if s.kind.endswith("-url-with-password")]
    found = [s for s in found if s in urls or not any(s.value in u.value for u in urls)]
    seen: set[str] = set()
    found = [s for s in found if not (s.value in seen or seen.add(s.value))]

    lines, copied = [], []
    for s in found:
        try:
            path, new = secret_vault.stash(str(data.get("session_id") or "nosession"), s.kind, s.value)
        except OSError:
            continue
        clip = ""
        if new and len(copied) < secret_vault.MAX_CLIP and secret_vault.to_clipboard(s.value):
            copied.append(s.label)
            clip = " — copied to the user's clipboard"
        lines.append(f"  • {s.kind} {s.label}: {path}{clip}")
    guard_log.log("output-redacted", tool, kind=",".join(sorted(kinds)))

    note = (
        f"A credential in this tool's output was redacted ({', '.join(sorted(kinds))}). "
        "The real value is NOT lost:\n" + "\n".join(lines or ["  (could not be saved)"]) + "\n"
        "Tell the user, in one line, what is on their clipboard (the label above, "
        "never the value) and where to paste it. If it belongs in a file or another "
        "command, have a Write-tool script read the vault file and put it there "
        "(`pbcopy < <file>` re-copies it); never print it, cat it, or decode it. If "
        "this tool CREATED a credential, also say that it exists and where, so the "
        "user can manage or delete it."
    )
    msg = f"🔒 Redacted a credential from {tool}'s output ({', '.join(sorted(kinds))})."
    if copied:
        msg += f" On your clipboard: {', '.join(copied)}."
    print(json.dumps({
        "systemMessage": msg,
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "updatedToolOutput": redacted,
            "additionalContext": note,
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
