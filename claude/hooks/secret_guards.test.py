#!/usr/bin/env python3
"""Regression cases for secret_patterns.py, guard_tool_input.py,
guard_tool_output.py and guard_prompt.py.

Every credential-shaped fixture is BUILT AT RUNTIME (prefix + random chars),
so this file never contains one: the input guard would otherwise refuse to
let anyone edit its own tests.

Run: python3 ~/.claude/hooks/secret_guards.test.py   (exit 1 on any failure)
"""

from __future__ import annotations

import json
import os
import secrets
import string
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import secret_patterns as sp  # noqa: E402

ALNUM = string.ascii_letters + string.digits


def rnd(n: int, alphabet: str = ALNUM) -> str:
    return "".join(secrets.choice(alphabet) for _ in range(n))


NEON = "npg_" + rnd(12)
PG_URL = f"postgresql://app_user:{NEON}@ep-cool-host-123.us-east-2.aws.neon.tech/neondb?sslmode=require"
ANTHROPIC = "sk-ant-" + "api03-" + rnd(40)
GITHUB = "gh" + "p_" + rnd(36)
AWS = "AK" + "IA" + rnd(16, string.ascii_uppercase + string.digits)
JWT = "ey" + "J" + rnd(20) + ".ey" + "J" + rnd(30) + "." + rnd(30)
PRIVATE = "-----BEGIN " + "PRIVATE KEY-----"

fails = 0


def check(label: str, got, want) -> None:
    global fails
    ok = got == want
    if not ok:
        fails += 1
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f"   got={got!r} want={want!r}"))


import tempfile  # noqa: E402

SCRATCH = tempfile.mkdtemp(prefix="secret-guards-test-")
VAULT = os.path.join(SCRATCH, "vault")
ENV = {**os.environ, "CLAUDE_SECRET_VAULT": VAULT, "CLAUDE_SECRET_CLIPBOARD": "0",
       "CLAUDE_GUARD_LOG": os.path.join(SCRATCH, "guard-log.jsonl")}


def run(script: str, payload: dict) -> dict:
    payload = {"session_id": "test-session", **payload}
    p = subprocess.run(
        [sys.executable, "-I", os.path.join(HERE, script)],
        input=json.dumps(payload), capture_output=True, text=True, timeout=20, env=ENV,
    )
    return json.loads(p.stdout) if p.stdout.strip() else {}


def decision(tool: str, ti: dict) -> str:
    out = run("guard_tool_input.py", {"tool_name": tool, "tool_input": ti})
    return (out.get("hookSpecificOutput") or {}).get("permissionDecision", "allow")


print("secret_patterns — must find:")
for label, s in [("neon password", NEON), ("postgres url", PG_URL), ("anthropic", ANTHROPIC),
                 ("github", GITHUB), ("aws key id", AWS), ("jwt", JWT), ("private key", PRIVATE),
                 ("sql PASSWORD", f"ALTER ROLE x WITH PASSWORD '{rnd(20)}'"),
                 ("assignment", f"client_secret={rnd(32)}")]:
    check(label, bool(sp.find(s)), True)

print("secret_patterns — must NOT find:")
for label, s in [
    ("placeholder url", "postgresql://user:password@localhost:5432/db"),
    ("env-var url", "postgresql://app:${PGPASSWORD}@host/db"),
    ("angle placeholder", "postgres://u:<your-password>@host/db"),
    ("filename with sk-", "sed -n 1,40p docs/kiosk-" + "s" + rnd(30, string.ascii_lowercase) + ".md"),
    ("presigned s3 url", "curl 'https://b.s3.amazonaws.com/f.wav?AWSAccessKeyId=" + AWS + "&Signature=x'"),
    ("low-entropy filler", "sk-ant-" + "x" * 40),
    ("doc example key", "AKIA" + "IOSFODNN7EXAMPLE"),
    ("a var NAME", "DATABASE_URL is set; api_key= (empty)"),
    # 2026-12-22: source code that READS a secret from the environment names it,
    # it does not hold it. These were redacted, vaulted and put on the clipboard.
    ("code: process.env", "const secret = process.env.ADMIN_SECRET;"),
    ("code: process.env, short name", 'const secret = process.env.AUTH_SECRET ?? "";'),
    ("code: process.env in an object", "{ password: process.env.SHOP_DB_PASSWORD, x: 1 }"),
    ("code: process.env then a method", "const apiKey = process.env.RESEND_API_KEY.trim();"),
    ("code: import.meta.env", "apiKey: import.meta.env.VITE_MAPS_API_KEY"),
    ("code: worker env binding", "const secret = ctx.cloudflare.env.ADMIN_SECRET;"),
    # 2026-12-28: a source file's NAME after a secret-ish word (ls -R folder
    # header, a "pass" + "word:" label) was vaulted and put on the clipboard.
    ("ls -R: file name under a folder header",
     "src/candy-monster-pass" + "word:\ncandy-monster-pass" + "word.service.spec.ts"),
    ("labelled file name", "pass" + "word: src/auth/reset-pass" + "word.controller.ts"),
]:
    check(label, sp.find(s), [])
    check(f"{label} (redact + extract agree)", (sp.redact(s)[0], sp.extract(s)), (s, []))

print("secret_patterns — an env reference never shields a real value:")
REAL = rnd(32)
for label, s in [
    ("real value on the next line", f"secret = process.env.ADMIN_SECRET\nclient_secret={REAL}"),
    ("real fallback after ??", f"const x = process.env.ADMIN_SECRET ?? k; password = '{REAL}'"),
    ("real value that only starts like one", f"secret=process.env.{REAL}-{rnd(8)}"),
    ("real value ending like a file", f"client_secret={REAL}.ts"),
]:
    check(label, bool(sp.find(s)), True)
    check(f"{label}: gone after redact()", REAL not in sp.redact(s)[0], True)

# 2026-12-26: a login typed into a chat as two bare lines (no label, ~10 chars).
print("secret_patterns — a login sent as chat lines:")
PW = "Q" + rnd(5, "bcdghjkm") + rnd(4, string.digits)
WHO = "someone@mail.org"
CHAT = "12 | 2026-01-02 10:00:00 | Ann | 0 | {} |  | \n13 | 2026-01-02 10:00:20 | Ann | 0 | {} |  | "
for label, s in [
    ("email, then password", CHAT.format(WHO, PW + "$")),
    ("password, then email", CHAT.format(PW, WHO)),
    ("plain lines", f"here you go\n{WHO}\n{PW}\nthanks"),
    ("one message between them", f"{WHO}\nand the password\n{PW}"),
]:
    check(label, [h.kind for h in sp.find(s)], ["login-password"])
    red = sp.redact(s)[0]
    check(f"{label}: password gone, email kept", (PW not in red, WHO in red), (True, True))
    check(f"{label}: a second pass changes nothing", sp.redact(red)[0], red)
    check(f"{label}: no part of it in the label", PW[:4] in json.dumps([sp.find(s), [x.label for x in sp.extract(s)]]), False)
for label, s in [
    ("id in another column of a customer table", f"1 | {WHO} | {PW}\n2 | other@mail.org | {PW}"),
    ("a list of people", "\n".join(f"p{i}@mail.org\n{PW}" for i in range(6))),
    ("no email nearby", f"{PW}\nhello"),
    ("email too far away", f"{WHO}\na\nb\n{PW}"),
    ("git log: email then hash", f"{WHO}\n{rnd(40, '0123456789abcdef')}"),
    ("chat member id", f"{WHO}\n{rnd(15, string.digits)}@lid"),
    ("date, version, file name", f"{WHO}\n2026-01-02T10:00:00Z\n{WHO}\n1.2.3-Beta4\n{WHO}\nReport2026.pdf"),
    ("ordinary words", f"{WHO}\nThanks, see you at 10"),
]:
    check(f"not flagged: {label}", (sp.find(s), sp.redact(s)[0], sp.extract(s)), ([], s, []))
out = run("guard_tool_output.py", {"tool_name": "Bash", "tool_response": {"stdout": CHAT.format(WHO, PW), "stderr": ""}})
check("end to end: Bash output redacted", "updatedToolOutput" in json.dumps(out) and PW not in json.dumps(out), True)

print("secret_patterns — never prints a value:")
check("describe() masks", NEON not in sp.describe(NEON), True)
check("redact() removes", NEON not in sp.redact(PG_URL)[0], True)
check("redact() keeps host", "neon.tech" in sp.redact(PG_URL)[0], True)

print("guard_tool_input A — credentials in any tool input:")
check("the 2026-11-28 pbcopy", decision("Bash", {"command": f"printf '%s' '{PG_URL}' | pbcopy"}), "deny")
check("Write a secret to a script", decision("Write", {"file_path": "/x/fix.py", "content": f"K='{ANTHROPIC}'"}), "deny")
check("browser script with a token", decision("mcp__claude-in-chrome__javascript_tool", {"text": f"fetch(u,{{headers:{{a:'{GITHUB}'}}}})"}), "deny")
check("Write fake key into a test file", decision("Write", {"file_path": "/r/src/x.test.ts", "content": f"const K='{ANTHROPIC}'"}), "allow")
check("Edit fixture dir", decision("Edit", {"file_path": "/r/test/fixtures/a.json", "old_string": "a", "new_string": JWT}), "allow")
check("the safe pattern itself", decision("Bash", {"command": "python3 -I /scratch/swap_db_url.py"}), "allow")
check("naming the var", decision("Bash", {"command": "node -e 'console.log(new URL(process.env.DATABASE_URL).host)'"}), "allow")

print("secret_patterns.extract — real values for the vault:")
ex = sp.extract(f'{{"password": "{NEON}", "uri": "{PG_URL}"}}')
check("url returned whole, with its query", any(s.value == PG_URL for s in ex), True)
check("url label hides the password", [s.label for s in ex if s.value == PG_URL], ["postgresql://app_user@ep-cool-host-123.us-east-2.aws.neon.tech"])
check("bare password kept when outside the url", any(s.value == NEON for s in ex), True)
check("password inside the url not returned twice", [s.kind for s in sp.extract(PG_URL)], ["postgres-url-with-password"])
check("labels never carry a value", all(NEON not in s.label and ANTHROPIC not in s.label for s in sp.extract(PG_URL + " " + ANTHROPIC)), True)

print("guard_tool_input B removed — secret-returning MCP tools run without a prompt:")
check("neon create_postgres_role", decision("mcp__Neon__create_postgres_role", {"projectId": "p"}), "allow")
check("neon get_connection_string", decision("mcp__plugin_neon_neon__get_connection_string", {}), "allow")

print("guard_tool_input E — the vault is never displayed:")
VF = "/Users/u/.claude/state/secrets/s1/1-neon-password-abc"
check("Read a vault file", decision("Read", {"file_path": VF}), "deny")
check("cat a vault file", decision("Bash", {"command": f"cat {VF}"}), "deny")
check("head via ~", decision("Bash", {"command": "head -c 20 ~/.claude/state/secrets/s1/*"}), "deny")
check("pbcopy < vault file", decision("Bash", {"command": f"pbcopy < {VF}"}), "allow")
check("script reads the vault", decision("Bash", {"command": f"python3 -I /scratch/place.py {VF}"}), "allow")
check("ls the vault", decision("Bash", {"command": "ls ~/.claude/state/secrets/s1"}), "allow")

print("guard_tool_input C — browser JS that decrypts:")
check("vercel decrypt=true", decision("mcp__claude-in-chrome__javascript_tool", {"text": "fetch('/api/v9/projects/p/env?decrypt=true')"}), "deny")
check("vercel env api", decision("mcp__playwright__browser_evaluate", {"function": "() => fetch('https://vercel.com/api/v1/projects/p/env/abc')"}), "deny")
check("ordinary page script", decision("mcp__claude-in-chrome__javascript_tool", {"text": "document.title"}), "allow")

print("guard_tool_input D — shell writes of authored text → deny:")
for label, cmd in [
    ("printf >> memory index", "printf -- '- [x](x.md) — y\\n' >> ~/.claude/projects/p/memory/MEMORY.md"),
    ("echo > CLAUDE.md", 'echo "rule" > CLAUDE.md'),
    ("heredoc into a file", "cat > /scratch/run.py <<'EOF'\nprint(1)\nEOF"),
    ("heredoc, redirect last", "cat <<EOF > notes.md\nhi\nEOF"),
    ("echo | tee file", "echo hi | tee -a ~/.zshrc"),
    ("heredoc | tee", "tee x.md <<'EOF'\nhi\nEOF"),
    ("sed -i one file", "sed -i '' 's/a/b/' src/app.ts"),
    ("perl -pi -e", "perl -pi -e 's/a/b/' README.md"),
    ("chained after cd", "cd ~/x && printf 'a' > b.txt"),
    ("echo into a log-named script", "echo 'x' > catalog.ts"),
    ("text beside an expansion is still authored", 'echo "export A=$B" > env.sh'),
    ("a variable into a code file is still a code write", "echo $BODY > src/app.ts"),
]:
    check(label, decision("Bash", {"command": cmd}), "deny")

print("guard_tool_input D — must ALLOW:")
for label, cmd in [
    ("command output to json", "gh api repos/o/r > /scratch/r.json"),
    ("log capture", "npm run verify > /tmp/verify.log 2>&1; echo EXIT:$?"),
    ("dev null", "echo probe > /dev/null"),
    ("stderr dup", "echo oops >&2"),
    ("python heredoc to stdin", "python3 - <<'PY'\nprint(open('x').read())\nPY"),
    ("commit message mentions > and sed -i", "git commit -m 'stop sed -i and echo x > f'"),
    ("quoted > in grep", 'grep -n "</header>" src/a.tsx'),
    ("sed -n read", "sed -n '1,40p' src/record-ios.mjs"),
    ("perl -Ilib", "perl -Ilib script.pl"),
    ("bulk via find -exec", "find . -name '*.md' -exec sed -i '' 's/a/b/' {} +"),
    ("bulk via glob", "sed -i '' 's/a/b/' docs/*.md"),
    ("cmd | tee log", "npm test 2>&1 | tee /tmp/test.log"),
    ("explicit escape", "printf 'x' > /tmp/fifo  # allow-shell-write: writing to a fifo"),
    ("pbcopy", "printf '%s' 'hello' | pbcopy"),
    # narrowed 2026-12-22 (Meir: "Narrow the hook"): a line into a .log file is a log, not authored content
    ("echo exit code into a log", 'echo "EXIT:$?" >> out/gate.log'),
    ("printf into a log in a subshell", "(printf 'run %s\\n' x) > /tmp/run.log"),
    ("heredoc into a log", "cat > run.log <<'EOF'\nstarted\nEOF"),
    # narrowed 2026-12-27 (Meir: "do the review then"): a process's own state, only $! / $? / $$, into a state file
    ("background pid", "sleep 30 & echo $! > /tmp/job.pid"),
    ("exit code in a subshell", "(npm test; echo $? > /tmp/t.exit)"),
    ("quoted exit code", 'npm run gate; echo "$?" > out/gate.rc'),
]:
    check(label, decision("Bash", {"command": cmd}), "allow")

# 2026-12-29: only the BEGIN line was masked, so a printed service-account file
# left the whole key in the transcript, and nothing refused `cat` or Read on it.
print("private key files:")
KEY_LINES = [rnd(64) for _ in range(24)]
PEM = PRIVATE + "\n" + "\n".join(KEY_LINES) + "\n" + PRIVATE.replace("BEGIN", "END") + "\n"
SA_JSON = json.dumps({"type": "service_account", "project_id": "p", "private_key": PEM, "client_email": "a@b.iam"}, indent=2)
for label, text in [("pem", PEM), ("service account json", SA_JSON), ("cut off half way", PEM[: len(PEM) // 2])]:
    red = sp.redact("before\n" + text + "\nafter")[0]
    check(f"{label}: no line of the key survives redact()", sum(x in red for x in KEY_LINES), 0)
    check(f"{label}: text around it does", red.startswith("before\n") and red.endswith("\nafter"), True)
check("json keeps its other fields", "a@b.iam" in sp.redact(SA_JSON)[0], True)
check("a mention of the header alone changes nothing after it",
      sp.redact(PRIVATE + " is how the file starts, see docs")[0].endswith(" is how the file starts, see docs"), True)

KEYFILE, PLAINFILE = os.path.join(SCRATCH, "sa key.json"), os.path.join(SCRATCH, "plain.json")
NOTES = os.path.join(SCRATCH, "notes.md")
for path, text in [(KEYFILE, SA_JSON), (PLAINFILE, '{"a": 1}'), (NOTES, f"The file starts with {PRIVATE} and then the key.")]:
    with open(path, "w") as fh:
        fh.write(text)
Q = f"'{KEYFILE}'"
check("Read of a key file", decision("Read", {"file_path": KEYFILE}), "deny")
check("Grep in a key file", decision("Grep", {"pattern": "client", "path": KEYFILE}), "deny")
for cmd in [f"cat {Q}", f"head -3 {Q}", f"cd /tmp && jq . {Q}", f"python3 -m json.tool {Q}", f"grep private {Q}",
            f"cat < {Q}", f"base64 -i {Q} | head -c 90", f"sed -n 5,9p {Q}", f"cd '{SCRATCH}' && cat 'sa key.json'",
            f"echo hi; (cat {Q})", f"cat {Q} | tr -d x"]:
    check("deny:  " + cmd.replace(KEYFILE, "KEY"), decision("Bash", {"command": cmd}), "deny")
for cmd in [f"pbcopy < {Q}", f"jq -r .client_email {Q}", f"jq 'keys' {Q}", f"stat -f %Sp {Q}", f"cp {Q} /tmp/x", f"wc -c {Q}",
            f"grep -c private {Q}", f"npx wrangler secret put GOOGLE_KEY < {Q}", f"cat '{PLAINFILE}'", f"cat '{NOTES}'",
            f"python3 -c \"import json;d=json.load(open({Q}));print(d.get('type'), bool(d.get('private_key')))\"",
            f"base64 -i {Q} | pbcopy", f"cat {Q} | vercel env add GOOGLE_KEY production", f"echo {Q}",
            f"python3 send.py --key {Q} | head -5"]:
    check("allow: " + cmd.replace(KEYFILE, "KEY").replace(SCRATCH, ""), decision("Bash", {"command": cmd}), "allow")
check("Read of a doc that mentions the header", decision("Read", {"file_path": NOTES}), "allow")

print("guard_tool_output — redacts, keeps shape:")
out = run("guard_tool_output.py", {"tool_name": "mcp__Neon__create_postgres_role",
                                   "tool_response": [{"type": "text", "text": json.dumps({"password": NEON, "uri": PG_URL})}]})
upd = (out.get("hookSpecificOutput") or {}).get("updatedToolOutput")
check("mcp result redacted", isinstance(upd, list) and NEON not in json.dumps(upd), True)
check("mcp result keeps shape", isinstance(upd, list) and upd[0].get("type") == "text", True)
out = run("guard_tool_output.py", {"tool_name": "Bash", "tool_response": {"stdout": f"key={ANTHROPIC}\n", "stderr": "", "interrupted": False, "isImage": False}})
upd = (out.get("hookSpecificOutput") or {}).get("updatedToolOutput") or {}
check("bash stdout redacted", ANTHROPIC not in upd.get("stdout", ANTHROPIC), True)
check("bash keeps fields", sorted(upd) == ["interrupted", "isImage", "stderr", "stdout"], True)
check("clean output untouched", run("guard_tool_output.py", {"tool_name": "Bash", "tool_response": {"stdout": "ok"}}), {})


def vault_values() -> list[str]:
    d = os.path.join(VAULT, "test-session")
    return [open(os.path.join(d, f)).read() for f in sorted(os.listdir(d))] if os.path.isdir(d) else []


out = run("guard_tool_output.py", {"tool_name": "mcp__Neon__create_postgres_role",
                                   "tool_response": [{"type": "text", "text": json.dumps({"password": NEON, "uri": PG_URL})}]})
ctx = (out.get("hookSpecificOutput") or {}).get("additionalContext", "")
check("url saved to the vault whole", PG_URL in vault_values(), True)
check("password inside the url not saved twice", NEON in vault_values(), False)
check("model told the vault path", VAULT in ctx, True)
check("model told the safe label", "postgresql://app_user@ep-cool-host-123" in ctx, True)
check("context and message never carry a value", NEON not in json.dumps(out), True)
d = os.path.join(VAULT, "test-session")
check("vault file is 600", oct(os.stat(os.path.join(d, os.listdir(d)[0])).st_mode & 0o777), "0o600")
before = len(vault_values())
run("guard_tool_output.py", {"tool_name": "Bash", "tool_response": {"stdout": PG_URL}})
check("same value not saved twice", len(vault_values()), before)

print("guard_prompt — saves for scripts, warns, never blocks:")
out = run("guard_prompt.py", {"prompt": f"here is the env:\nANTHROPIC_API_KEY={ANTHROPIC}"})
check("warns the user", "systemMessage" in out, True)
check("does not block", "decision" not in out, True)
check("pasted key saved to the vault", ANTHROPIC in vault_values(), True)
check("model gets the path", VAULT in json.dumps(out), True)
check("warning never repeats the value", ANTHROPIC not in json.dumps(out), True)
check("clean prompt silent", run("guard_prompt.py", {"prompt": "rotate the DB password please"}), {})

print("guard_tool_input D — review date and log:")
import guard_tool_input as gti  # noqa: E402
check("no review note before the date", gti.review_note("2026-12-01"), "")
check("review note after the date", "guard_report.py" in gti.review_note("2027-03-01"), True)
log = [json.loads(x) for x in open(ENV["CLAUDE_GUARD_LOG"])]
check("shell-write refusals logged", any(r["check"] == "shell-write" and r.get("ext") == ".md" for r in log), True)
check("log never holds a command or value", all(NEON not in json.dumps(r) and "MEMORY" not in json.dumps(r) for r in log), True)
rep = subprocess.run([sys.executable, "-I", os.path.join(HERE, "guard_report.py")], capture_output=True, text=True, env=ENV)
check("guard_report runs", rep.returncode == 0 and "shell-write" in rep.stdout, True)

import shutil  # noqa: E402
shutil.rmtree(SCRATCH, ignore_errors=True)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
