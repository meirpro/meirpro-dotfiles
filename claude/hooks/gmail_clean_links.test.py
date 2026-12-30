#!/usr/bin/env python3
"""Regression cases for gmail_clean_links.py.

Run: python3 ~/.claude/hooks/gmail_clean_links.test.py   (exit 1 on any failure)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.join(HERE, "gmail_clean_links.py")
sys.path.insert(0, HERE)
from mail_format import join_wraps, to_html  # noqa: E402

APP = "mcp__01234567-89ab-cdef-0123-456789abcdef__"  # desktop app: connector UUID
CLI = "mcp__claude_ai_Gmail__"

fails = 0


def check(label: str, got, want) -> None:
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f"\n       got  {got!r}\n       want {want!r}"))


def run(tool: str, tool_input: dict) -> dict | None:
    """The real hook, as Claude Code runs it. None = no opinion, call goes on."""
    result = subprocess.run(
        [sys.executable, "-I", HOOK],
        input=json.dumps({"tool_name": tool, "tool_input": tool_input}),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)["hookSpecificOutput"] if result.stdout.strip() else None


def denied(tool: str, tool_input: dict) -> bool:
    out = run(tool, tool_input)
    return bool(out) and out["permissionDecision"] == "deny"


print("denied: a link in a plain field")
for prefix in (APP, CLI):
    for name in ("send_message", "reply", "create_draft", "update_draft"):
        check(prefix + name, denied(prefix + name, {"body": "See https://example.com/a"}), True)
check("forward uses forwardText", denied(APP + "forward", {"forwardText": "see example.com"}), True)
check("bare domain", denied(APP + "reply", {"body": "It is on example.com."}), True)
check("Hebrew prefix touching the domain", denied(APP + "reply", {"body": "זה ב-example.com"}), True)
check("body beside htmlBody", denied(APP + "reply", {"body": "example.com", "htmlBody": "<p>x</p>"}), True)

print("passes: nothing to fix")
check("htmlBody only", run(APP + "send_message", {"htmlBody": "<p>https://example.com</p>"}), None)
check("no link", run(APP + "send_message", {"body": "Hi, all done. Version 3.5, e.g. this."}), None)
check("email address only", run(APP + "send_message", {"body": "Write to first.last@example.com"}), None)
check("file names", run(APP + "send_message", {"body": "README.md, app.py, setup.sh, data.json"}), None)
check("draftId only", run(APP + "send_message", {"draftId": "r1"}), None)
check("body: null", run(APP + "update_draft", {"draftId": "r1", "body": None}), None)
check("a read tool", run(APP + "get_thread", {"body": "https://example.com"}), None)
check("another server's reply", run("mcp__slack__reply", {"body": "https://example.com"}), None)
check(
    "session send_message",
    run("mcp__ccd_session_mgmt__send_message", {"body": "https://example.com"}),
    None,
)

print("the converted message")
out = run(APP + "send_message", {"to": ["a@example.com"], "body": "See https://example.com/a"})
check("never auto-approves or rewrites silently", sorted(out), [
    "hookEventName", "permissionDecision", "permissionDecisionReason",
])
converted = '<p>See <a href="https://example.com/a">https://example.com/a</a></p>'
check("reason carries it", converted in out["permissionDecisionReason"], True)
check("and it passes the hook", run(APP + "send_message", {"htmlBody": converted}), None)


def link(url: str, href: str | None = None, ltr: str = "") -> str:
    return f'<a{ltr} href="{href or url}">{url}</a>'


check("paragraphs and line breaks", to_html("a\nb\n\nc example.com"),
      f"<p>a<br>b</p><p>c {link('example.com', 'https://example.com')}</p>")
check("indent kept", to_html("x:\n  - example.com"),
      f"<p>x:<br>&nbsp;&nbsp;- {link('example.com', 'https://example.com')}</p>")
check("the space after a link stays a space", to_html("example.com and more"),
      f"<p>{link('example.com', 'https://example.com')} and more</p>")
check("html escaped", to_html("<b> & https://example.com/?a=1&b=2"),
      "<p>&lt;b&gt; &amp; " + link("https://example.com/?a=1&amp;b=2") + "</p>")
check("sentence punctuation stays outside", to_html("(see https://example.com/a)."),
      f"<p>(see {link('https://example.com/a')}).</p>")
check("balanced brackets stay inside", to_html("https://example.com/a_(b)"),
      f"<p>{link('https://example.com/a_(b)')}</p>")
# A link must never point at a shorter, different domain.
check(".co.il is not .co", to_html("example.co.il"), f"<p>{link('example.co.il', 'https://example.co.il')}</p>")
check(".company is not .com", to_html("example.company"),
      f"<p>{link('example.company', 'https://example.company')}</p>")
check("unknown ending is not cut short", to_html("example.community"), "<p>example.community</p>")
check("query with no slash", to_html("https://example.com?a=1"), f"<p>{link('https://example.com?a=1')}</p>")
check("email left alone", to_html("a.b@example.com or example.com"),
      f"<p>a.b@example.com or {link('example.com', 'https://example.com')}</p>")
ltr_link = link("example.com", "https://example.com", ' dir="ltr"')
check("Hebrew is right-to-left, its link is not", to_html("שלום example.com\n\nHello"),
      f'<p dir="rtl">שלום {ltr_link}</p><p>Hello</p>')
check("quoted wrapped link is unwrapped",
      to_html("https://www.google.com/url?q=http://example.com/x&source=gmail&ust=1&sa=E"),
      f"<p>{link('http://example.com/x')}</p>")

print("hard-wrapped text (2026-12-29)")
WRAPPED = (
    "Hi Dan,\n\n"
    "The numbers for Dallas and Tampa changed since the last version, because\n"
    "two machines moved in December. Everything else is the same as what you\n"
    "saw last week.\n\n"
    "- The first item is long enough that the agent cut it in the middle of\n"
    "  the sentence, like a comment in code\n"
    "- The second item is short\n\n"
    "Thanks,\nMeir"
)
JOINED = (
    "Hi Dan,\n\n"
    "The numbers for Dallas and Tampa changed since the last version, because two machines moved in "
    "December. Everything else is the same as what you saw last week.\n\n"
    "- The first item is long enough that the agent cut it in the middle of the sentence, like a comment in code\n"
    "- The second item is short\n\n"
    "Thanks,\nMeir"
)
check("joined, and nothing else moved", join_wraps(WRAPPED)[0], JOINED)
check("joining twice changes nothing", join_wraps(JOINED), (JOINED, []))
for name in ("send_message", "reply", "create_draft", "update_draft"):
    out = run(CLI + name, {"body": WRAPPED})
    check(name + " is stopped", bool(out) and out["permissionDecision"], "deny")
reason = out["permissionDecisionReason"]
check("it tells the agent to rewrite, and where the breaks are",
      ("Rewrite the message" in reason, "version, because | two machines" in reason), (True, True))
check("it does not hand back a repaired text", "two machines moved in December. Everything" in reason, False)
check("whole lines pass", run(CLI + "reply", {"body": JOINED}), None)
check("forwardText too", denied(APP + "forward", {"forwardText": WRAPPED}), True)
out = run(APP + "reply", {"body": WRAPPED + "\n\nexample.com"})
reason = out["permissionDecisionReason"]
check("wrapped and with a link: one message asks for both",
      ("Rewrite the message" in reason, "in `htmlBody` WITHOUT `body`" in reason), (True, True))
HEBREW = (
    "אני רוצה לעדכן שהדוח של ינואר מוכן ונמצא באתר, והמספרים של דאלאס\n"
    "ושל טמפה השתנו מאז הגרסה הקודמת כי שתי מכונות עברו מקום בדצמבר\n"
    "וכל השאר נשאר כמו שהיה"
)
check("Hebrew", len(join_wraps(HEBREW)[1]), 2)
BR = "<p>The numbers for Dallas and Tampa changed since the last version, because<br>two machines moved.</p>"
out = run(APP + "send_message", {"htmlBody": BR})
check("a <br> inside a sentence", bool(out) and "because" in out["permissionDecisionReason"], True)

print("line breaks that are meant")
for label, text in {
    "one long line per paragraph": "x " * 200 + "\n\n" + "y " * 200,
    "a list with no bullets, one thing per line":
        "Paper, 2,000 sheets, for the drawing machine at the mall\nPens, 10-pack, black, for the drawing machine",
    "address": "Example Company\n1498 Example Street, Springfield, Massachusetts 01101\nUnited States",
    "a line, then a list": "Whenever they need someone at the machine do two things\n1. Enter the stock\n2. Check the door",
    "commands, one per line":
        "- git clone https://github.com/example/CRM.git C:\\Dev\\CRM and then open it\n- git clone the other one",
    "a link on its own line": "Shared only with you, the read only file with the settings\nhttps://example.com/file",
    "a link ends the line": "It is at https://github.com/example/kiosk-standard-long-name-here\nthis one is active",
    "sign-off": "I will bring all of the papers with me tomorrow morning,\nMeir",
    "sentences on their own lines": "I moved the two machines to the new account today.\nplease check them.",
    "quoted mail": "> The numbers for Dallas and Tampa changed since the last version, because\n> two machines moved",
    "log lines": "- 11:38 AM ET: declined, 01287 FAILURE CV\n- 11:39 AM ET: declined, 01287 FAILURE CV",
}.items():
    check(label, join_wraps(text), (text, []))
check("html source newlines are not breaks", run(APP + "reply", {"htmlBody": BR.replace("<br>", "\n")}), None)
check("one <div> per line is the way to keep them",
      run(APP + "reply", {"htmlBody": BR.replace("<br>", "</div><div>")}), None)
check("<pre> is left alone", run(APP + "reply", {"htmlBody": "<pre>" + WRAPPED + "</pre>"}), None)

print("all passed" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
