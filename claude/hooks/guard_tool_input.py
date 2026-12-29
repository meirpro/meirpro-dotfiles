#!/usr/bin/env python3
"""PreToolUse, every tool: four mechanical refusals.

INCIDENT (2026-11-28, offboarding a contractor in another repo). An agent
rotating a prod database password exposed it in the transcript three times,
and broke four other rules it had in prose:

  1. called an MCP tool (Neon `create_postgres_role`) whose RESULT is a fresh
     prod password, without a word to the user first;
  2-3. put the full connection string inside `printf '…' | pbcopy` in Bash —
     every Bash command is shown — and then did it again;
  6. ran page JavaScript against the Vercel dashboard API with `decrypt=true`
     to learn which database five env vars pointed at, when the variable
     names alone would have answered;
  9. appended to a memory file with `printf … >> MEMORY.md` despite a saved
     memory saying to use the Edit tool.

Prose did not hold, so each of those is now a refusal:

  A. CREDENTIAL IN INPUT — any tool input carrying a credential-shaped value
     (secret_patterns.py) is denied. Exempt: Write/Edit into a test or fixture
     path, where fake keys are expected. No inline escape: there is no good
     reason for a real secret to be in a tool call.
  B. (removed 2026-11-29: see below.)
  E. THE VAULT — a Read of, or a displaying shell command on, a file in
     ~/.claude/state/secrets (secret_vault.py) is denied. `pbcopy < file` and
     a script that reads it are fine: nothing is shown.
  F. PRIVATE KEY FILES (2026-12-29) — a Read of, or a displaying shell command
     on, any file that HOLDS a private key (service-account JSON, PEM, ssh key)
     is denied. It looks at the content, so no path has to be listed here.
     Scripts that load the file, `cmd < file`, and pipes that end in pbcopy or a
     secret store are fine.
  C. BROWSER JS THAT DECRYPTS — page scripts asking a secrets API for
     decrypted values are denied. Reading names is enough; ask the user.
  D. SHELL WRITES OF AUTHORED TEXT — `echo/printf … > f`, `cat <<EOF > f`,
     `… | tee f` fed by literal text, `sed -i` / `perl -i` on a file. Anything
     the Write/Edit tools can do goes through them: they show a reviewable
     diff and fire the format/lint hooks. Command OUTPUT (`jq … > out.json`,
     `npm test > run.log`) is not authored text and stays allowed.
     Escape hatch, inline and reasoned: `# allow-shell-write: <reason>`.
     Bulk mechanical edits (`find … -exec sed -i`, `xargs sed -i`, a glob)
     are allowed: Edit cannot do 200 files.

WHAT IT DOES NOT DO: it is not a sandbox. `python3 script.py` that writes a
file is invisible here, and that is fine: the script itself was written with
the Write tool, which is the point. False negatives are acceptable; a false
positive costs a round trip, so every rule needs both a target AND a trigger.

Tests: guard_tool_input.test.py (fixtures built at runtime so the test file
never contains a credential-shaped literal).
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guard_log  # noqa: E402
import secret_patterns  # noqa: E402

# ── A ────────────────────────────────────────────────────────────────────────
TEST_PATH = re.compile(
    r"(^|/)(tests?|__tests__|__mocks__|fixtures?|spec|testdata)/|\.(test|spec)\.[A-Za-z0-9]+$"
)

SAFE_PATTERN = """\
The safe pattern (2026-11-28) — the agent moves a secret without ever seeing it:
  1. The USER creates or resets the credential in the provider's console and
     copies it. Only they see it.
  2. You write a small script with the Write tool that reads it from
     `pbpaste` (or an env var), checks its SHAPE (scheme, user, host, length),
     writes it where it belongs, and prints only key names / user@host.
  3. Run it with `python3 -I <script>`; verify with a second script that
     prints only a non-secret fact (e.g. current_user).
Need the value in a command? Pass it via the environment, never argv."""


def check_credentials(tool: str, ti: dict) -> str | None:
    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit") and TEST_PATH.search(
        str(ti.get("file_path") or ti.get("notebook_path") or "")
    ):
        return None
    hits = secret_patterns.find(json.dumps(ti))
    if not hits:
        return None
    shown = ", ".join(f"{h.kind} {h.masked}" for h in hits[:3])
    return (
        f"BLOCKED — this {tool} call contains a credential ({shown}).\n"
        "Tool inputs are shown in the transcript, which is stored, summarized and "
        "re-read: the value would be exposed the moment this runs. Never put a "
        "secret VALUE in a command, a file you write, a browser script or a "
        "message.\n\n" + SAFE_PATTERN + "\n\n"
        "If the value already reached the transcript, tell the user plainly and "
        "recommend rotating it; do not repeat it."
    )


# ── B (removed 2026-11-29) ──────────────────────────────────────────────────
# B used to `ask` before an MCP tool that returns a secret. The user dropped it:
# guard_tool_output.py now sends such a value to their clipboard and the vault,
# and the model sees only a label. "Prove the plan before creating anything
# privileged on prod" stays a prose rule (CLAUDE.md), which no hook can judge.


# ── E ────────────────────────────────────────────────────────────────────────
# The vault (secret_vault.py) holds real values for scripts to read. Reading
# one into the transcript is the leak the vault exists to prevent.
VAULT_RE = re.compile(r"\.claude/state/secrets(/|\b)")
DISPLAY_CMDS = re.compile(
    r"(?:^|[\s;&|(`$])(cat|head|tail|less|more|bat|nl|xxd|od|hexdump|strings|grep|rg|awk|sed|cut|tr|base64|"
    r"echo|printf|diff|cmp|wc|sort|uniq|file|column|jq)\b"
)


def check_vault(tool: str, ti: dict) -> str | None:
    blob = json.dumps(ti)
    if not VAULT_RE.search(blob):
        return None
    if tool in ("Read", "Grep", "NotebookRead") or (tool == "Bash" and DISPLAY_CMDS.search(str(ti.get("command") or ""))):
        return (
            "BLOCKED — that would display a file from the secrets vault "
            "(~/.claude/state/secrets). Those files exist so the value never enters the "
            "transcript. Move it with `pbcopy < <file>` or a Write-tool script run via "
            "`python3 -I` that reads the file and prints only names, matches and "
            "user@host."
        )
    return None


# ── F ────────────────────────────────────────────────────────────────────────
KEY_FILE_MAX = 65536
SHOWS_CONTENT = set(
    "cat head tail less more bat nl xxd od hexdump strings grep egrep fgrep rg awk gawk sed gsed cut tr "
    "base64 jq column sort uniq fold rev tac paste diff".split()
)
# Ends of a pipe that swallow what they are given.
SWALLOWS = re.compile(r"^(?:pbcopy|wc|shasum|sha256sum|md5|openssl)\b|\b(?:secret (?:put|set|bulk)|env add)\b")
QUIET_GREP = re.compile(r"^-[a-zA-Z]*[qcl]")
SAFE_JQ = re.compile(r"^(?:keys|\.(?:type|project_id|client_email|client_id|private_key_id|token_uri))$")


def is_key_file(path: str, base: str) -> bool:
    path = os.path.join(base or "/", os.path.expandvars(os.path.expanduser(path)))
    try:
        if not os.path.isfile(path):
            return False
        with open(path, encoding="utf-8", errors="replace") as fh:
            return secret_patterns.holds_private_key(fh.read(KEY_FILE_MAX))
    except (OSError, ValueError):
        return False


def shows_key(cmd: str, base: str) -> str | None:
    """The key file a command would print, or None."""
    for line in strip_heredoc_bodies(cmd).split("\n"):
        pipeline: list[list[str]] = [[]]
        for tok in [*(tokens(line) or []), ";"]:
            if tok in ("|", "|&"):
                pipeline.append([])
            elif tok not in SEPARATORS:
                pipeline[-1].append(tok)
            else:
                swallowed = len(pipeline) > 1 and SWALLOWS.search(" ".join(pipeline[-1]))
                for seg in pipeline:
                    words = [w.lstrip("(") for w in seg]
                    while words and (words[0] in PREFIX_WORDS or re.match(r"^[A-Za-z_]\w*=", words[0])):
                        words = words[1:]
                    if not words:
                        continue
                    name, rest = os.path.basename(words[0]), words[1:]
                    if name == "cd" and rest:
                        base = os.path.join(base, os.path.expandvars(os.path.expanduser(rest[0])))
                    shows = name in SHOWS_CONTENT or (name.startswith("python") and rest[:2] == ["-m", "json.tool"])
                    if (
                        not shows
                        or swallowed
                        or (name.endswith("grep") and any(QUIET_GREP.match(w) for w in rest))
                        or (name == "jq" and any(SAFE_JQ.match(w) for w in rest))
                    ):
                        continue
                    for word in rest:
                        if is_key_file(word.rstrip(")"), base):
                            return word
                pipeline = [[]]
    return None


def check_key_file(tool: str, ti: dict, cwd: str) -> str | None:
    if tool in ("Read", "Grep"):
        path = str(ti.get("file_path") or ti.get("path") or "")
        path = path if path and is_key_file(path, cwd) else ""
    elif tool == "Bash":
        path = shows_key(str(ti.get("command") or ""), cwd)
    else:
        return None
    if not path:
        return None
    return (
        f"BLOCKED — {path} holds a private key, and this would print it into the transcript.\n"
        "Which key it is: `jq -r .client_email <file>` (also .client_id, .project_id, .type, or `jq keys`).\n"
        "Moving it: `cp`, `pbcopy < <file>`, or `<command> < <file>`. Using it: a script that loads the file and "
        "prints only results."
    )


# ── C ────────────────────────────────────────────────────────────────────────
BROWSER_JS = re.compile(r"(?i)(javascript_tool|browser_evaluate|evaluate_script|browser_run_code)")
DECRYPT = re.compile(
    r"(?i)decrypt(ed)?\s*[=:]\s*['\"]?(true|1)\b|[?&]decrypt=|vercel\.com/api/[^'\"\s]*/env"
)


def check_browser(tool: str, ti: dict) -> str | None:
    if not BROWSER_JS.search(tool):
        return None
    code = json.dumps(ti)
    if not DECRYPT.search(code):
        return None
    return (
        "BLOCKED — this page script asks a secrets API for DECRYPTED values (or reads "
        "the Vercel env API). The decrypted secrets land in the page context under "
        "agent code, whatever you print. Read the variable NAMES (the dashboard "
        "list, `vercel env ls`) or ask the user which database/host a variable "
        "points at."
    )


# ── D ────────────────────────────────────────────────────────────────────────
ALLOW_SHELL_WRITE = re.compile(r"#\s*allow-shell-write:\s*\S")
SEPARATORS = {";", "&&", "||", "|", "&", "|&", "\n"}
PREFIX_WORDS = {"sudo", "env", "command", "nohup", "time", "then", "do", "else", "!", "{", "("}
AUTHORED_CMDS = {"echo", "printf"}
LOG_TARGET = re.compile(r"\.log\)*$")
PROCESS_STATE = re.compile(r"^\$[!?$]\)*$")
HEREDOC_RE = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")


def strip_heredoc_bodies(cmd: str) -> str:
    """Keep each heredoc opener line, drop its body (document content, not commands)."""
    out, delim = [], None
    for line in cmd.split("\n"):
        if delim is not None:
            if line.strip() == delim:
                delim = None
            continue
        out.append(line)
        m = HEREDOC_RE.search(line)
        if m and "<<<" not in line[: m.start() + 3]:
            delim = m.group(2)
    return "\n".join(out)


def is_file_target(t: str) -> bool:
    return bool(t) and not t.startswith("/dev/") and not t.startswith("&") and t != "-"


def tokens(line: str) -> list[str] | None:
    lex = shlex.shlex(line, posix=True, punctuation_chars=";&|<>")
    lex.whitespace_split = True
    lex.commenters = ""
    try:
        return list(lex)
    except ValueError:  # unbalanced quotes: give up rather than guess
        return None


def check_shell_write(cmd: str) -> str | None:
    if ALLOW_SHELL_WRITE.search(cmd):
        return None
    bulk = bool(re.search(r"\bxargs\b|-exec\b", cmd))
    for line in strip_heredoc_bodies(cmd).split("\n"):
        toks = tokens(line)
        if not toks:
            continue
        # Split into segments, remembering whether the previous segment fed
        # authored text into a pipe.
        segs: list[tuple[list[str], str]] = []
        cur: list[str] = []
        for t in toks:
            if t in SEPARATORS:
                segs.append((cur, t))
                cur = []
            else:
                cur.append(t)
        segs.append((cur, ""))

        piped_authored = False
        for seg, sep in segs:
            words = [w for w in seg]
            i = 0
            while i < len(words) and (words[i] in PREFIX_WORDS or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[i])):
                i += 1
            if i >= len(words):
                piped_authored = False
                continue
            cmdword = os.path.basename(words[i])
            rest = words[i + 1 :]
            authored_stdin = any(t in ("<<", "<<-", "<<<") or t.startswith("<<") for t in rest) or piped_authored
            targets = []
            j = 0
            while j < len(rest):
                if rest[j] in (">", ">>", ">|") and j + 1 < len(rest):
                    targets.append(rest[j + 1])
                    j += 2
                    continue
                j += 1
            file_targets = [t for t in targets if is_file_target(t)]

            authored = cmdword in AUTHORED_CMDS or (cmdword == "cat" and authored_stdin)
            # A line into a .log file is a log, not authored content (narrowed 2026-12-22, Meir: "Narrow the hook";
            # 145 of 491 refusals in 30 days were `echo … > x.log`).
            file_targets = [t for t in file_targets if not LOG_TARGET.search(t)]
            # A process's own state (`echo $! > job.pid`, `echo $? > t.exit`) is not authored either (narrowed
            # 2026-12-27, Meir: "do the review then"; 15 of 84 refusals since 12-22 were pid and exit-code files).
            said = rest[: next((k for k, w in enumerate(rest) if w in (">", ">>", ">|")), len(rest))]
            if cmdword == "echo" and said and all(PROCESS_STATE.match(w) for w in said):
                authored = False
            if authored and file_targets:
                return shell_write_msg(f"{cmdword} … > {file_targets[0]}", file_targets[0])
            if cmdword == "tee" and authored_stdin:
                args = [a for a in rest if not a.startswith("-") and a not in (">", ">>", "<<", "<<-", "<<<")]
                args = [a for a in args if is_file_target(a)]
                if args:
                    return shell_write_msg(f"tee {args[0]}", args[0])
            if cmdword in ("sed", "gsed", "perl") and not bulk:
                opts = [a for a in rest if a.startswith("-")]
                # `-i`, `-i.bak`, `-pi` — but not `perl -Ilib` (an i mid-word).
                if any(re.match(r"^-[a-zA-Z]*i(\.\w*)?$", o) or o.startswith("--in-place") for o in opts):
                    files = [a for a in rest if not a.startswith("-") and is_file_target(a)]
                    # last arg(s) after the script are the files; a glob = bulk
                    if files and not any(ch in files[-1] for ch in "*?["):
                        if len(files) >= 2 or cmdword == "perl" or "-e" in rest:
                            return shell_write_msg(f"{cmdword} -i {files[-1]}", files[-1], edit=True)
            piped_authored = sep == "|" and (
                cmdword in AUTHORED_CMDS or (cmdword == "cat" and authored_stdin)
            )
    return None


# D is broad on purpose (the user: "anything that can use edit or write
# tools"): on 30 days of history it matched 6.7% of Bash calls. Whether that
# friction pays is decided by measuring, not by remembering to: every refusal
# is logged (guard_log.py), and after REVIEW_AFTER the refusal itself tells
# the agent to raise the review with the user. Move the date when reviewed.
REVIEW_AFTER = "2027-02-22"  # reviewed 2026-12-22 (.log writes) and 2026-12-27 (pid/exit-code files)


def review_note(today: str | None = None) -> str:
    today = today or time.strftime("%Y-%m-%d")
    if today <= REVIEW_AFTER:
        return ""
    return (
        f"\n\nREVIEW DUE: this rule's review date ({REVIEW_AFTER}) has passed. Tell the "
        "user once this session, and run `python3 ~/.claude/hooks/guard_report.py` "
        "to show how often it fired, so they can keep it, soften it to a warning, "
        "or narrow it. Then carry on with the Write/Edit tool."
    )


def shell_write_msg(what: str, target: str, edit: bool = False) -> str:
    tool = "Edit" if edit else "Write (or Edit, for a change to an existing file)"
    ext = os.path.splitext(target)[1][:8] or "(none)"
    guard_log.log("shell-write", "Bash", kind=what.split(" ", 1)[0], ext=ext)
    return shell_write_text(what, target, tool) + review_note()


def shell_write_text(what: str, target: str, tool: str) -> str:
    return (
        f"BLOCKED — writing authored text to a file through the shell (`{what}`).\n"
        f"Use the {tool} tool for {target}. Edit/Write show a reviewable diff, fire "
        "the format and lint hooks, and keep the content out of a command line "
        "(where a secret would be displayed). This covers every file: memory "
        "files, CLAUDE.md, scripts in the scratchpad, commit-message files.\n\n"
        "Allowed without this: capturing COMMAND OUTPUT (`jq … > out.json`, "
        "`cmd > run.log 2>&1`), `/dev/null`, bulk edits via `find -exec` / "
        "`xargs` / a glob. If the shell genuinely is right here, add an inline "
        "`# allow-shell-write: <reason>` to the command."
    )


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    tool = data.get("tool_name") or ""
    ti = data.get("tool_input") or {}
    if not isinstance(ti, dict):
        return 0

    reason, check = None, ""
    for name, fn in (("credential-in-input", lambda: check_credentials(tool, ti)),
                     ("vault-display", lambda: check_vault(tool, ti)),
                     ("key-file-display", lambda: check_key_file(tool, ti, str(data.get("cwd") or ""))),
                     ("browser-decrypt", lambda: check_browser(tool, ti))):
        reason = fn()
        if reason:
            check = name
            guard_log.log(check, tool)
            break
    if not reason and tool == "Bash":
        reason = check_shell_write(str(ti.get("command") or ""))  # logs itself
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }}))
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
