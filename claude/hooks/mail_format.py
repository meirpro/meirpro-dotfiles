"""How outgoing mail text is shaped: whole lines and clean links.

One place for the rules, so every way of sending gives the reader the same mail:
  * gmail_clean_links.py, the hook on the Gmail connector;
  * any script that sends through the Gmail API itself.

HARD WRAPS (2026-12-29). An agent writes prose the way it writes code and breaks
the line every 70 to 80 characters. Measured with an unsent draft: the connector
never cuts a long line, but it turns every newline in `body` into a <br>, so the
reader gets short chopped lines. cut_sentences() finds them, and whoever wrote
the mail is told to rewrite it (the user, 2026-12-30: that is the AI's job, not a
guess by a script). Only a break in the MIDDLE of a sentence whose line was full
counts: lists, addresses, sign-offs, quoted mail and one-thing-per-line do not.
Checked against 126 plain bodies sent from this machine: none flagged.
join_wraps() is for READING: Gmail cuts the plain copy of received mail.

LINKS (2026-12-22): see gmail_clean_links.py.
"""

from __future__ import annotations

import html
import re
from urllib.parse import parse_qs, urlsplit

# ── links ────────────────────────────────────────────────────────────────────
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


# ── hard wraps ───────────────────────────────────────────────────────────────
MIN_WIDTH, MAX_WIDTH = 45, 120  # a paragraph whose widest line is outside this was not wrapped by hand
FULL = 0.75  # a line this full, counting the next line's first word, broke for lack of room
LIST_ITEM = re.compile(r"\s*(?:[-*\u2022\u2013\u2014\u00b7]|\d{1,3}[.)]|[A-Za-z][.)])\s")
QUOTED = re.compile(r"\s*>")
SENTENCE_END = re.compile(r"[.!?:;\u2026][)\]\"'\u201d\u2019]*$")


def _ends_with_link(line: str) -> bool:
    return bool(LINK.search(line.split()[-1]))


def _wrapped(run: list[str]) -> list[int]:
    """Indexes i where run[i] / run[i + 1] is one sentence cut in two."""
    lines = [line.strip() for line in run]
    width = max(map(len, lines))
    if len(lines) < 2 or not MIN_WIDTH <= width <= MAX_WIDTH:
        return []
    full = [
        i
        for i in range(len(lines) - 1)
        # A link that starts a line was put there: "the settings file:" / its address.
        if not LINK.match(lines[i + 1]) and len(lines[i]) + 1 + len(lines[i + 1].split()[0]) > FULL * width
    ]
    cut = [
        i
        for i in full
        if len(lines[i]) >= MIN_WIDTH and not SENTENCE_END.search(lines[i]) and not _ends_with_link(lines[i])
    ]
    # A lowercase start is a sentence going on. Hebrew has no case, so one such
    # break may be a title over its text: two in one paragraph are not.
    sure = [i for i in cut if lines[i + 1][0].islower()]
    likely = [i for i in cut if RTL.match(lines[i + 1])]
    return full if sure or len(likely) >= 2 else []


def join_wraps(text: str) -> tuple[str, list[str]]:
    """(the text with cut sentences back on one line, each cut as 'end | start')."""
    out: list[str] = []
    cuts: list[str] = []
    run: list[str] = []

    def flush() -> None:
        if not run:
            return
        joins = set(_wrapped(run))
        merged = run[0]
        for i, line in enumerate(run[1:]):
            if i in joins:
                cuts.append(f"\u2026{run[i].strip()[-30:]} | {line.strip()[:30]}\u2026")
                merged = merged.rstrip() + " " + line.strip()
            else:
                out.append(merged)
                merged = line
        out.append(merged)
        run.clear()

    for line in text.replace("\r\n", "\n").split("\n"):
        if not line.strip() or QUOTED.match(line):
            flush()
            out.append(line)
            continue
        if LIST_ITEM.match(line):
            flush()
        run.append(line)
    flush()
    return ("\n".join(out), cuts) if cuts else (text, cuts)


def cut_sentences(text: str) -> list[str]:
    """Where a sentence is broken over two lines, each as 'end | start'."""
    return join_wraps(text)[1]


def html_cuts(markup: str) -> list[str]:
    """The same cuts written as <br> in HTML. A newline in the source is only a
    space to the reader, and <pre> keeps its lines on purpose."""
    text = re.sub(r"(?is)<(style|script|head|pre|table)\b.*?</\1>", "\n\n", markup)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</?(?:p|div|li|ul|ol|h\d|blockquote)\b[^>]*>", "\n\n", text)
    return cut_sentences(html.unescape(re.sub(r"<[^>]+>", "", text)))
