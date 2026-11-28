#!/usr/bin/env python3
"""UserPromptSubmit: warn when the USER's own message carries a credential.

INCIDENT (2026-11-28): during a credential rotation the user pasted a whole
secret-bearing env file into the chat. That was the user, not the agent, but
the result is the same: the value now lives in the transcript.

Warn, never block. A blocking UserPromptSubmit hook cannot keep the prompt off
disk (Claude Code's docs: "A blocking hook isn't a way to keep a secret off
disk"), so blocking would only lose the user's message while protecting
nothing. Instead:
  • `systemMessage` tells the user, so they can rotate the value;
  • `additionalContext` tells the model not to repeat or reuse it.

Not covered: pasted IMAGES (a screenshot of a connection string). No hook sees
image content; the CLAUDE.md "Secrets" section carries that rule in prose.
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import secret_patterns  # noqa: E402


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    hits = secret_patterns.find(str(data.get("prompt") or ""))
    if not hits:
        return 0
    kinds = ", ".join(sorted({h.kind for h in hits}))
    print(json.dumps({
        "systemMessage": (
            f"⚠️ Your message contains what looks like a credential ({kinds}). It is now "
            "in this session's transcript on disk. Rotate it if it is real, and next "
            "time copy it to the clipboard and let the agent's script move it instead "
            "of pasting it."
        ),
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": (
                f"The user's message contains a credential ({kinds}). Never repeat it, "
                "quote it, or put it in any tool input (the input guard will refuse). "
                "Say once, briefly, that it is now in the transcript and should be "
                "rotated; then carry on with the clipboard→file script pattern."
            ),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
