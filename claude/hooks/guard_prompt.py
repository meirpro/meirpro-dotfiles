#!/usr/bin/env python3
"""UserPromptSubmit: when the USER's own message carries a credential, save it
to the session vault so the agent can USE it without ever repeating it, and
remind the user it is now in the transcript.

INCIDENT (2026-11-28): during a credential rotation the user pasted a whole
secret-bearing env file into the chat, believing one key was a dev key. The
agent then found, by comparing, that it was the live database URL.

THE USER'S CALL (2026-11-29): a paste can be deliberate. "If i clearly put it
there, so that the agent can find where it's at (by comparing, not reading live
keys to look at it, but by scripting it without looking), then it should do
it." The warning stays, since it is cheap and catches the accidental paste.
So:
  • every credential found is saved to the vault (secret_vault.py) — NOT
    copied to the clipboard, which already holds what the user just pasted;
  • `systemMessage` reminds the user, so they can rotate it if it was a slip;
  • `additionalContext` gives the model the vault paths and a label, and the
    rule: when the user asked for something done with it, do it with a script
    that reads the vault file and prints only names, matches and host names.

Never blocks. A blocking UserPromptSubmit hook cannot keep the prompt off
disk (Claude Code's docs: "A blocking hook isn't a way to keep a secret off
disk"), so blocking would lose the message and protect nothing.

Not covered: pasted IMAGES (a screenshot of a connection string). No hook sees
image content; the CLAUDE.md "Secrets" section carries that rule in prose.
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guard_log  # noqa: E402
import secret_patterns  # noqa: E402
import secret_vault  # noqa: E402


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    prompt = str(data.get("prompt") or "")
    hits = secret_patterns.find(prompt)
    if not hits:
        return 0
    kinds = ", ".join(sorted({h.kind for h in hits}))
    lines = []
    for s in secret_patterns.extract(prompt):
        try:
            path, _ = secret_vault.stash(str(data.get("session_id") or "nosession"), s.kind, s.value)
        except OSError:
            continue
        lines.append(f"  • {s.kind} {s.label}: {path}")
    guard_log.log("prompt-credential", "UserPromptSubmit", kind=kinds)
    print(json.dumps({
        "systemMessage": (
            f"🔑 Your message contains what looks like a credential ({kinds}). It is now "
            "in this session's transcript; rotate it if that was a slip. The agent can "
            "use it from a private file without displaying it."
        ),
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": (
                f"The user's message contains a credential ({kinds}). Each value is saved, "
                "readable only by scripts:\n" + "\n".join(lines or ["  (could not be saved)"]) + "\n"
                "Never repeat, quote or print it, and never put it in a tool input (the "
                "input guard refuses). If the user asked for something done with it (find "
                "which env var or file holds it, put it in a file, rotate it, check it "
                "works), do that with a Write-tool script run via `python3 -I` that reads "
                "the vault file and prints only key names, file names, match/no-match "
                "and user@host. Compare against existing secrets by equality or hash, "
                "never by displaying them. If they did not ask for anything with it, it "
                "was probably a slip: say once that it should be rotated."
            ),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
