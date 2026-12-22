#!/usr/bin/env python3
"""PreToolUse, Gmail connector: a link never goes out in a plain-text body.

INCIDENT (2026-12-21). Mail sent by agents through the claude.ai Gmail
connector showed readers `https://www.google.com/url?q=http://example.com&
source=gmail&ust=...&sa=E` where the agent had written `example.com`. The
connector rewrites every URL it finds, and in a plain `body` the rewritten URL
IS the visible text.

MEASURED 2026-12-22 with unsent drafts, read back raw:
  * `body` with a URL or bare domain -> visible text rewritten, in both the
    text/plain and the text/html part it generates. No way around it.
  * `htmlBody` -> the visible text stays exactly as written; only the href
    behind it is wrapped, and Gmail hides that on hover and on "copy link".
  * email addresses are left alone in both.
  * `dir="auto"` is stripped from htmlBody, `dir="rtl"` is kept. So moving a
    Hebrew body to htmlBody needs an explicit dir or it renders left-aligned.

WHAT IT DOES: when `body` (or `forwardText`) holds a link, the call is denied
and the reason carries the same message converted to HTML, ready to resend as
`htmlBody` with no plain field.

WHY DENY AND NOT `updatedInput`: in auto mode a call whose input a hook changed
is denied anyway ("a hook changed this call's input after auto mode reviewed
it"), except for a few built-in tools. Pairing the rewrite with "allow" would
get past that by auto-approving outgoing mail, which this hook must never do.

NOT FLAGGED: htmlBody-only calls, text with no link, email addresses, file
names (`README.md`, `app.py`), and same-named tools of other servers.

Tests: python3 ~/.claude/hooks/gmail_clean_links.test.py
"""

from __future__ import annotations

import html
import json
import re
import sys
from urllib.parse import parse_qs, urlsplit

# The server segment is a connector UUID in the desktop app and
# `claude_ai_Gmail` in the CLI, so the match is on the tool name plus one of
# those two shapes. Other servers also have a `send_message` or a `reply`.
GMAIL_TOOL = re.compile(
    r"^mcp__(?:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|\w*gmail\w*)"
    r"__(?:send_message|reply|create_draft|update_draft|forward)$",
    re.I,
)
PLAIN_FIELDS = ("body", "forwardText")

# Endings that are links in ordinary prose. Left out on purpose because they
# are also file extensions: md, py, sh, rs, pl, zip, mov.
TLDS = (
    "com|net|org|edu|gov|info|biz|io|app|dev|ai|co|me|tv|cc|ly|gg|xyz|us|uk|il|ca|au|de|fr|eu|"
    "shop|store|link|online|site|tech|cloud|page|company|pro"
)
LINK = re.compile(
    r"https?://[^\s<>\"'\u201c\u201d\u2026]+"
    # A bare domain. The lookbehind and the `@` in the lookahead keep both
    # halves of an email address out; ASCII classes let a Hebrew prefix touch it.
    r"|(?<![A-Za-z0-9_@./:])(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+(?:" + TLDS + r")"
    r"(?![A-Za-z0-9_@-])(?!\.[A-Za-z0-9])(?::\d+)?(?:[/?#][^\s<>\"'\u201c\u201d\u2026]*)?",
    re.I,
)
RTL = re.compile(r"[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]")
LATIN = re.compile(r"[A-Za-z]")
OPENS = {")": "(", "]": "[", "}": "{"}


def trim(url: str) -> str:
    """Drop sentence punctuation, and a closing bracket the URL never opened."""
    while url:
        last = url[-1]
        if last in ".,;:!?*\u05f4":
            url = url[:-1]
        elif last in OPENS and url.count(last) > url.count(OPENS[last]):
            url = url[:-1]
        else:
            break
    return url


def unwrap(url: str) -> str:
    """A connector-wrapped URL quoted from an earlier mail -> the real one."""
    parts = urlsplit(url)
    if parts.netloc.lower() == "www.google.com" and parts.path == "/url":
        query = parse_qs(parts.query)
        if query.get("source") == ["gmail"] and query.get("q"):
            return query["q"][0]
    return url


def text_html(text: str) -> str:
    """Escape, keeping line breaks, indents and runs of spaces. `text` may start
    mid-line (after a link), so a single leading space there stays a space."""
    out = html.escape(text, quote=False)
    out = re.sub(r"(?<=\n) +|  +", lambda m: "&nbsp;" * len(m.group(0)), out)
    return out.replace("\n", "<br>")


def to_html(text: str) -> str:
    paragraphs = []
    for block in re.split(r"\n[ \t]*\n", text.replace("\r\n", "\n").strip("\n")):
        if not block.strip():
            continue
        prose = LINK.sub("", block)
        rtl_letters = len(RTL.findall(prose))
        is_rtl = rtl_letters > 0 and rtl_letters >= len(LATIN.findall(prose))
        out, last = [], 0
        for match in LINK.finditer(block):
            written = trim(match.group(0))
            shown = unwrap(written)
            href = shown if re.match(r"https?://", shown, re.I) else "https://" + shown
            out.append(text_html(block[last : match.start()]))
            ltr = ' dir="ltr"' if is_rtl else ""
            out.append(f'<a{ltr} href="{html.escape(href)}">{html.escape(shown, quote=False)}</a>')
            last = match.start() + len(written)
        out.append(text_html(block[last:]))
        opening = '<p dir="rtl">' if is_rtl else "<p>"
        paragraphs.append(opening + "".join(out) + "</p>")
    return "".join(paragraphs)


def refusal(tool: str, tool_input: dict) -> str | None:
    if not GMAIL_TOOL.match(tool):
        return None
    field = next(
        (f for f in PLAIN_FIELDS if isinstance(tool_input.get(f), str) and LINK.search(tool_input[f])),
        None,
    )
    if not field:
        return None
    why = (
        f"Not sent. `{field}` contains a link, and the Gmail connector would show the reader a long "
        "https://www.google.com/url?q=... address instead of it. In `htmlBody` the text stays clean."
    )
    if str(tool_input.get("htmlBody") or "").strip():
        return f"{why}\nMake the same call again with your `htmlBody` and WITHOUT `{field}`."
    return (
        f"{why}\nMake the same call again WITHOUT `{field}`, every other field unchanged, and with this "
        f"as `htmlBody` (your text, converted):\n\n{to_html(tool_input[field])}"
    )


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
    # may let an ugly link through, but never stops mail from going out.
    main()
