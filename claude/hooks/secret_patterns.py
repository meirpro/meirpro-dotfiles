"""Credential-shaped strings: the ONE list every secret guard reads.

Imported by guard_tool_input.py (PreToolUse, every tool), guard_tool_output.py
(PostToolUse, MCP results) and guard_prompt.py (UserPromptSubmit). One list, so
a pattern added for one surface protects all three.

WHY (2026-11-28, a contractor offboarding in another repo): an agent called an
MCP tool whose RESULT carried a new prod database password, then put the full
connection string inside a Bash `printf ... | pbcopy`, twice. Every rule it
broke already existed in prose. These patterns make the shape itself the
trigger, so remembering the rule is no longer what stands in the way.

WHAT IS DELIBERATELY NOT FLAGGED
  • Placeholders: `user:password@`, `${DB_PASSWORD}`, `<token>`, `****`, `xxxx`,
    anything containing EXAMPLE / example / placeholder / dummy / fake / test.
  • Low-entropy filler (`aaaaaaaa…`, `12345678…`): a real key is random.
  • Names of secrets (`DATABASE_URL`, `api_key=`) with no value next to them —
    naming a variable is how the safe pattern talks about it.
  • Public identifiers that only look like keys: Stripe `pk_`, Sentry DSN
    public keys, Google OAuth client IDs. Leaking them costs nothing.
  • An AWS access key ID inside a presigned URL (`AWSAccessKeyId=`,
    `X-Amz-Credential=`): the ID is public and the URL is meant to be fetched.
  • A prefix glued to a word: `docs/kiosk-setup.md` is not an `sk-` key. Every
    prefix needs a non-alphanumeric character (or the start) in front of it.
  • Code that READS a variable: `process.env.ADMIN_SECRET`, `import.meta.env.X`,
    a Worker's `env.X`. It names the secret, it does not hold it. Until
    2026-12-22 these were redacted out of source files, and the variable's name
    was saved to the vault and copied over the user's clipboard. Only a value
    that is ENTIRELY such a reference is skipped (_ENV_REF, fullmatch), and
    only for the weak word-then-value rule: every prefix rule still applies.

Measured before turning anything on (30 days of transcripts, 250,860 tool
inputs): the 2026-11-28 pbcopy calls were the only real hits. The false
positives that shaped the rules above were a filename, an S3 presigned URL and
fake keys in test files (the input guard exempts test paths).

Never print a match. `describe()` returns a masked shape (first 4 chars +
length) so a block message can say WHAT tripped without repeating it.
"""

from __future__ import annotations

import math
import re
from typing import NamedTuple

# A prefix only counts at a token boundary (see "glued to a word" above).
_B = r"(?<![A-Za-z0-9])"

# Distinctive-prefix tokens: the prefix alone is strong evidence, so the only
# extra test is entropy (rules out `sk-ant-xxxxxxxxxxxxxxxxxxxx` in docs).
_PREFIXED: list[tuple[str, str]] = [
    ("postgres-url-with-password", r"postgres(?:ql)?://[^\s:/@'\"]+:(?P<v>[^\s@'\"]{8,})@[^\s/'\"]+"),
    ("mysql/redis/mongo-url-with-password", r"(?:mysql|rediss?|mongodb(?:\+srv)?|amqps?)://[^\s:/@'\"]*:(?P<v>[^\s@'\"]{8,})@[^\s/'\"]+"),
    ("neon-password", rf"{_B}(?P<v>npg_[A-Za-z0-9]{{12,}})"),
    ("anthropic-key", rf"{_B}(?P<v>sk-ant-[A-Za-z0-9_\-]{{24,}})"),
    ("openai-key", rf"{_B}(?P<v>sk-(?:proj-|svcacct-)?[A-Za-z0-9_\-]{{32,}})"),
    ("github-token", rf"{_B}(?P<v>gh[pousr]_[A-Za-z0-9]{{30,}})"),
    ("github-pat", rf"{_B}(?P<v>github_pat_[A-Za-z0-9_]{{40,}})"),
    ("aws-access-key", rf"(?<!AWSAccessKeyId=)(?<!X-Amz-Credential=){_B}(?P<v>(?:AKIA|ASIA)[0-9A-Z]{{16}})"),
    ("slack-token", rf"{_B}(?P<v>xox[abprs]-[A-Za-z0-9\-]{{10,}})"),
    ("stripe-secret", rf"{_B}(?P<v>(?:sk|rk)_live_[A-Za-z0-9]{{20,}})"),
    ("google-api-key", rf"{_B}(?P<v>AIza[0-9A-Za-z_\-]{{35}})"),
    ("vercel-token", rf"{_B}(?P<v>vc[pk]_[A-Za-z0-9]{{24,}})"),
    ("resend-key", rf"{_B}(?P<v>re_[A-Za-z0-9]{{8,}}_[A-Za-z0-9]{{16,}})"),
    ("private-key-block", r"(?P<v>-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----)"),
    ("jwt", rf"{_B}(?P<v>eyJ[A-Za-z0-9_\-]{{10,}}\.eyJ[A-Za-z0-9_\-]{{10,}}\.[A-Za-z0-9_\-]{{16,}})"),
    # SQL: CREATE/ALTER ROLE … PASSWORD '…' (a role created through run_sql).
    ("sql-password", r"(?i)\bPASSWORD\s+'(?P<v>[^'\s]{8,})'"),
]

# A secret-ish WORD followed by a long random value. Weaker evidence than a
# prefix, so it needs more entropy and a longer value.
_ASSIGNED = re.compile(
    r"(?i)\b(?:password|passwd|pwd|secret|client_secret|api[_-]?key|access[_-]?token|auth[_-]?token|private[_-]?key)"
    r"[\"']?\s*[:=]\s*[\"']?(?P<v>[A-Za-z0-9+/_\-\.=]{20,})"
)

_PLACEHOLDER = re.compile(
    r"(?i)example|placeholder|dummy|fake|sample|redacted|changeme|your[_-]|test|"
    r"xxxx|\*\*\*\*|\.\.\.|<[^>]*>|\$\{|\$[A-Z_]{3,}|%[sd]|\{\{"
)

# The whole value is a reference to an environment variable, optionally with one
# method call on the end (`process.env.X.trim`). UPPER_SNAKE names only.
_ENV_REF = re.compile(r"=*(?:[A-Za-z_][A-Za-z0-9_]*\.)*env\.[A-Z][A-Z0-9_]*(?:\.[a-z][A-Za-z]*)?")

# The whole value is a source file's name: lowercase, ending in a code or text
# extension. 2026-12-28: `ls -R` printed a folder named `…-password:` with
# `candy-monster-password.service.spec.ts` on the next line, and that file name
# was redacted, vaulted and put on the clipboard as a 38-character "password".
# A generated secret has capitals or no extension, so it never fully matches.
_FILE_NAME = re.compile(
    r"[a-z0-9_\-./]+\.(?:ts|tsx|js|jsx|mjs|cjs|py|json|md|ya?ml|sql|sh|kt|java|go|rs|rb|"
    r"css|scss|html|txt|log|lock|toml|xml|swift|dart|vue|svelte)"
)

_COMPILED = [(name, re.compile(rx)) for name, rx in _PREFIXED]


# A LOGIN SENT AS CHAT LINES: an email alone on one line, a password alone on a
# line next to it. No prefix, no `password=` label, and far under 20 characters,
# so nothing above can see it.
#
# INCIDENT (2026-12-26): an agent read a chat export with sqlite3; two logins
# typed that way reached the model and the transcript.
#
# The position is the evidence, so it is strict: both must fill their whole cell
# (a line, or the same `|` column of a nearby row), at most _LOGIN_REACH lines
# apart. NOT flagged, on purpose:
#   • an id in ANOTHER column of a row that has an email (a customer table);
#   • a column with more than _LOGIN_MAX_EMAILS emails (a list of people);
#   • hashes, dates, versions, file names, `x=y`, and chat ids (`1234567@lid`);
#   • a password on the SAME line as its email, or inside a JSON string with
#     escaped newlines: not covered, no incident yet.
# Measured on 30 days of transcripts (951 files, 469,811 tool inputs and
# results): the two real passwords, plus 4 `…@…` ids that _LOGIN_NOT excludes.
_LOGIN_REACH = 2
_LOGIN_MAX_EMAILS = 5
_LOGIN_EMAIL = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")
_LOGIN_PASSWORD = re.compile(
    r"(?=[^a-z]*[a-z])(?=\D*\d)(?=.*[A-Z!@#$%^&*?+=])[^\s|,;:/\\<>(){}\[\]\"'`]{8,40}"
)
_LOGIN_NOT = re.compile(
    r"(?i)[0-9a-f\-]{8,40}|v?\d+(?:\.\d+)+\S*|\d{4}-\d\d-\d\d\S*|[\w\-]+\.[a-z]{2,5}"
    r"|[a-z_]\w*=.*|\d{6,}@\w+|.+@.+\.[a-z]{2,}"
)


def login_spans(text: str) -> list[tuple[int, int]]:
    """(start, end) of every password that sits alone beside a lone email."""
    if "@" not in text:
        return []
    rows: list[list[tuple[int, int, str]]] = []  # per line: (column, start, cell)
    emails: list[tuple[int, int]] = []  # (line, column)
    pos = 0
    for i, line in enumerate(text.split("\n")):
        row, at = [], pos
        for col, cell in enumerate(line.split("|")):
            s = cell.strip()
            if s:
                row.append((col, at + cell.index(s), s))
                if _LOGIN_EMAIL.fullmatch(s):
                    emails.append((i, col))
            at += len(cell) + 1
        rows.append(row)
        pos += len(line) + 1
    out: set[tuple[int, int]] = set()
    for i, col in emails:
        if sum(1 for _, c in emails if c == col) > _LOGIN_MAX_EMAILS:
            continue
        for row in rows[max(0, i - _LOGIN_REACH) : i + _LOGIN_REACH + 1]:
            for c, start, s in row:
                if c == col and _LOGIN_PASSWORD.fullmatch(s) and not _LOGIN_NOT.fullmatch(s) and not _PLACEHOLDER.search(s):
                    out.add((start, start + len(s)))
    return sorted(out)


# A private key WITH its body: header, base64 lines, and the END line when it is
# there. Line breaks may be real or written as \n (a service-account JSON).
#
# 2026-12-29: redact() used to mask only the BEGIN line, so a printed key file
# left the whole key readable in the transcript. Found before it happened, while
# building a tool around such a file.
_NL = r"(?:\\+[nr]|\s)"
_KEY_BLOCK = re.compile(
    r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----"
    r"(?:[A-Za-z0-9+/=\s\\:,\-]{0,20000}?-----END (?:[A-Z]+ )?PRIVATE KEY-----"
    rf"|(?:{_NL}+[A-Za-z0-9+/=]{{16,}})+)"
)


def holds_private_key(text: str) -> bool:
    """True for a real key body, not for prose or code that names the header."""
    return any(len(m.group(0)) > 200 for m in _KEY_BLOCK.finditer(text))


class Hit(NamedTuple):
    kind: str
    masked: str


def entropy(s: str) -> float:
    if not s:
        return 0.0
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in (s.count(ch) for ch in set(s)))


def _real(value: str, min_entropy: float) -> bool:
    if _PLACEHOLDER.search(value) or _ENV_REF.fullmatch(value) or _FILE_NAME.fullmatch(value):
        return False
    return entropy(value) >= min_entropy


def describe(value: str) -> str:
    """A masked shape that is safe to print: never more than 4 characters."""
    return f"{value[:4]}…({len(value)} chars)"


def find(text: str, limit: int = 5) -> list[Hit]:
    """Credential-shaped values in `text`, masked. Empty list when clean."""
    hits: list[Hit] = []
    if not text:
        return hits
    for name, rx in _COMPILED:
        for m in rx.finditer(text):
            v = m.group("v")
            # The whole match is checked for placeholders too: in a URL the
            # tell (`<password>`, `${PGPASSWORD}`) can sit outside the value.
            if _PLACEHOLDER.search(m.group(0)):
                continue
            if name == "private-key-block" or entropy(v) >= 3.0:
                hits.append(Hit(name, describe(v)))
                if len(hits) >= limit:
                    return hits
    for m in _ASSIGNED.finditer(text):
        v = m.group("v")
        if _real(v, 3.8) and not v.isalpha():
            hits.append(Hit("secret-assignment", describe(v)))
            if len(hits) >= limit:
                return hits
    # Length only: 4 characters of a short human password are half of it.
    hits.extend(Hit("login-password", f"({e - s} chars)") for s, e in login_spans(text))
    return hits[:limit]


class Secret(NamedTuple):
    kind: str
    value: str  # the REAL value: never print it, never put it in a hook message
    label: str  # safe to show: `scheme://user@host` for a URL, else describe()


_URL_TAIL = re.compile(r"[^\s'\"<>]*")


def extract(text: str) -> list[Secret]:
    """The real values behind find(), for the vault (secret_vault.py) and the
    clipboard. A connection URL is returned WHOLE (scheme to the end of its
    query), because the URL is what gets pasted; its password is not returned
    a second time. A private key is not returned: it already lives in a file, and
    nobody pastes one."""
    out: list[Secret] = []
    if not text:
        return out
    work = text
    for name, rx in _COMPILED:
        if name == "private-key-block":
            continue
        for m in rx.finditer(work):
            v = m.group("v")
            if _PLACEHOLDER.search(m.group(0)) or entropy(v) < 3.0:
                continue
            if name.endswith("-url-with-password"):
                tail = _URL_TAIL.match(work, m.end())
                value = m.group(0) + (tail.group(0) if tail else "")
                scheme, rest = value.split("://", 1)
                user = rest.split(":", 1)[0]
                host = rest.split("@", 1)[1].split("/", 1)[0].split("?", 1)[0]
                label = f"{scheme}://{user}@{host}"
                s, e = m.start(), m.end() + (len(tail.group(0)) if tail else 0)
            else:
                value, label = v, describe(v)
                s, e = m.span("v")
            out.append(Secret(name, value, label))
            # Blank the span so a later pattern (the npg_ password inside a
            # URL) does not return the same secret again.
            work = work[:s] + " " * (e - s) + work[e:]
    for m in _ASSIGNED.finditer(work):
        v = m.group("v")
        if _real(v, 3.8) and not v.isalpha():
            out.append(Secret("secret-assignment", v, describe(v)))
    out.extend(Secret("login-password", text[s:e], f"chat password ({e - s} chars)") for s, e in login_spans(text))
    seen: set[str] = set()
    return [s for s in out if not (s.value in seen or seen.add(s.value))]


def redact(text: str) -> tuple[str, list[Hit]]:
    """Replace every credential value in `text` with a masked marker."""
    hits = find(text, limit=1000)
    if not hits:
        return text, hits
    out = text
    for s, e in reversed(login_spans(text)):  # from the end, so offsets stay valid
        out = out[:s] + "[REDACTED login-password]" + out[e:]
    out = _KEY_BLOCK.sub("[REDACTED private-key-block]", out)

    def sub(m: re.Match[str], kind: str, min_entropy: float) -> str:
        v = m.group("v")
        if _PLACEHOLDER.search(m.group(0)) or (kind != "private-key-block" and entropy(v) < min_entropy):
            return m.group(0)
        if kind == "secret-assignment" and (_ENV_REF.fullmatch(v) or _FILE_NAME.fullmatch(v)):
            return m.group(0)
        s, e = m.span("v")
        base = m.start()
        whole = m.group(0)
        return whole[: s - base] + f"[REDACTED {kind}]" + whole[e - base :]

    for name, rx in _COMPILED:
        out = rx.sub(lambda m, n=name: sub(m, n, 3.0), out)
    out = _ASSIGNED.sub(lambda m: sub(m, "secret-assignment", 3.8), out)
    return out, hits
