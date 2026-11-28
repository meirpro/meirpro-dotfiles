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


def run(script: str, payload: dict) -> dict:
    p = subprocess.run(
        [sys.executable, "-I", os.path.join(HERE, script)],
        input=json.dumps(payload), capture_output=True, text=True, timeout=20,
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
]:
    check(label, sp.find(s), [])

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

print("guard_tool_input B — MCP tools that return a secret → ask:")
check("neon create_postgres_role", decision("mcp__Neon__create_postgres_role", {"projectId": "p"}), "ask")
check("neon get_connection_string", decision("mcp__plugin_neon_neon__get_connection_string", {}), "ask")
check("rotate_auth_oauth_client_secret", decision("mcp__x__rotate_auth_oauth_client_secret", {}), "ask")
check("ordinary MCP read", decision("mcp__Neon__list_projects", {}), "allow")
check("sentry search", decision("mcp__sentry__search_issues", {"query": "x"}), "allow")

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
]:
    check(label, decision("Bash", {"command": cmd}), "allow")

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

print("guard_prompt — warns, never blocks:")
out = run("guard_prompt.py", {"prompt": f"here is the env:\nDATABASE_URL={PG_URL}"})
check("warns the user", "systemMessage" in out, True)
check("does not block", "decision" not in out, True)
check("warning never repeats the value", NEON not in json.dumps(out), True)
check("clean prompt silent", run("guard_prompt.py", {"prompt": "rotate the DB password please"}), {})

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
