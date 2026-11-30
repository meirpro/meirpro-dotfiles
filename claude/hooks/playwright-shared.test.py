#!/usr/bin/env python3
"""Tests for playwright-shared: one server, started once under a race, kept
across /clear, stopped cleanly. Runs a real server on a spare port (needs npx
and a cached @playwright/mcp; ~5 s).

    python3 ~/.claude/hooks/playwright-shared.test.py
"""
import json, os, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "playwright-shared")
PORT = "8961"
ENV = {**os.environ, "PLAYWRIGHT_SHARED_PORT": PORT, "PLAYWRIGHT_SHARED_DIR": tempfile.mkdtemp()}
fails = []


def run(cmd, stdin=""):
    return subprocess.run([SCRIPT, cmd], input=stdin, capture_output=True, text=True, env=ENV, timeout=90)


def servers():
    out = subprocess.run(["ps", "-A", "-o", "command"], capture_output=True, text=True).stdout
    return sum(1 for l in out.splitlines() if f"--port {PORT}" in l and "node" in l and "npm exec" not in l)


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


try:
    check("starts down", "down" in run("status").stdout)
    procs = [subprocess.Popen([SCRIPT, "ensure"], env=ENV) for _ in range(3)]
    for p in procs:
        p.wait(timeout=90)
    check("three racing ensures leave it up", " up " in run("status").stdout)
    time.sleep(1)
    check("exactly one server process", servers() == 1)
    t = time.time()
    run("ensure")
    check("fast path under 300 ms", time.time() - t < 0.3)
    run("stop-if-last", json.dumps({"reason": "clear"}))
    check("/clear does not stop it", " up " in run("status").stdout)
    run("stop")
    time.sleep(2)
    check("stop brings it down", "down" in run("status").stdout and servers() == 0)
finally:
    run("stop")

print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
