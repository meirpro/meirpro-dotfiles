#!/usr/bin/env python3
"""PreToolUse, Gmail connector: outgoing mail has whole lines and clean links.

INCIDENT 1 (2026-12-21), LINKS. Mail sent by agents through the claude.ai Gmail
connector showed readers `https://www.google.com/url?q=http://example.com&
source=gmail&ust=...&sa=E` where the agent had written `example.com`. The
connector rewrites every URL it finds, and in a plain `body` the rewritten URL
IS the visible text.

MEASURED 2026-12-22 with unsent drafts, read back raw:
  * `body` with a URL or bare domain -> visible text rewritten, in both the
    text/plain and the text/html part it generates. No way around it.
  * `htmlBody` -> the visible text stays exactly as written; only the href
    behind it is wrapped, and Gmail hides that on hover and on "copy link".
    Re-measured 2026-12-29: true for a bare domain with no <a> around it too.
  * email addresses are left alone in both.
  * `dir="auto"` is stripped from htmlBody, `dir="rtl"` is kept. So moving a
    Hebrew body to htmlBody needs an explicit dir or it renders left-aligned.

INCIDENT 2 (2026-12-29), LINE BREAKS. The user kept seeing mail cut at a
character limit, "as if youre writing code". The connector keeps long lines
whole but makes every newline a <br>, so a sentence the agent wrapped at 76
characters stays wrapped for the reader. The rule was already written down
(CLAUDE.md, "one line per point, no hard wraps") and nothing enforced it.

WHAT IT DOES: when a plain field holds a link or a cut sentence, the call is
denied and the reason carries the same message fixed, ready to resend: joined
lines as the same field, or, with a link, converted to `htmlBody`. A <br>
inside a sentence of `htmlBody` is denied with the places to fix. The rules
themselves are in mail_format.py.

WHY DENY AND NOT `updatedInput`: in auto mode a call whose input a hook changed
is denied anyway ("a hook changed this call's input after auto mode reviewed
it"), except for a few built-in tools. Pairing the rewrite with "allow" would
get past that by auto-approving outgoing mail, which this hook must never do.

NOT FLAGGED: text with no link and no cut sentence, email addresses, file names
(`README.md`, `app.py`), lists, addresses, sign-offs, quoted mail, <pre>, and
same-named tools of other servers.

The file keeps its first name because running sessions call it by that path,
and `python3 <missing file>` exits 2, which would block every mail.

Tests: python3 ~/.claude/hooks/gmail_clean_links.test.py
"""

from __future__ import annotations

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mail_format import LINK, html_cuts, join_wraps, to_html  # noqa: E402

# The server segment is a connector UUID in the desktop app and
# `claude_ai_Gmail` in the CLI, so the match is on the tool name plus one of
# those two shapes. Other servers also have a `send_message` or a `reply`.
GMAIL_TOOL = re.compile(
    r"^mcp__(?:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|\w*gmail\w*)"
    r"__(?:send_message|reply|create_draft|update_draft|forward)$",
    re.I,
)
PLAIN_FIELDS = ("body", "forwardText")
ON_PURPOSE = "If a break is meant to be there (an address, a verse), use `htmlBody` with each line in its own <div>."


def shown(cuts: list[str]) -> str:
    more = f" and {len(cuts) - 3} more" if len(cuts) > 3 else ""
    return "; ".join(f'"{cut}"' for cut in cuts[:3]) + more


def refusal(tool: str, tool_input: dict) -> str | None:
    if not GMAIL_TOOL.match(tool):
        return None
    markup = str(tool_input.get("htmlBody") or "")
    for field in PLAIN_FIELDS:
        text = tool_input.get(field)
        if not isinstance(text, str):
            continue
        joined, cuts = join_wraps(text)
        link = LINK.search(text)
        if not cuts and not link:
            continue
        why = ["Not sent."]
        if cuts:
            why.append(
                f"`{field}` has line breaks in the middle of sentences ({shown(cuts)}). The reader sees every one "
                "as a short chopped line. Write one line per paragraph or bullet, however long."
            )
        if link:
            why.append(
                f"`{field}` contains a link, and the Gmail connector would show the reader a long "
                "https://www.google.com/url?q=... address instead of it. In `htmlBody` the text stays clean."
            )
        reason = " ".join(why)
        if markup.strip():
            return f"{reason}\nMake the same call again with your `htmlBody` and WITHOUT `{field}`."
        if link:
            return (
                f"{reason}\nMake the same call again WITHOUT `{field}`, every other field unchanged, and with this "
                f"as `htmlBody` (your text, converted):\n\n{to_html(joined)}"
            )
        return (
            f"{reason} {ON_PURPOSE}\nMake the same call again, every other field unchanged, with this as "
            f"`{field}` (your text, joined):\n\n{joined}"
        )
    cuts = html_cuts(markup)
    if cuts:
        return (
            f"Not sent. `htmlBody` has a <br> in the middle of a sentence ({shown(cuts)}). The reader sees short "
            f"chopped lines. Remove those <br>s, one <p> or <li> per point, and make the same call again. {ON_PURPOSE}"
        )
    return None


def main() -> None:
    payload = json.load(sys.stdin)
    reason = refusal(str(payload.get("tool_name") or ""), payload.get("tool_input") or {})
    if reason:
        output = {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
        print(json.dumps({"hookSpecificOutput": output}))


if __name__ == "__main__":
    # A crash exits 1, which Claude Code reports without blocking: a bug here
    # may let an ugly mail through, but never stops mail from going out.
    main()
