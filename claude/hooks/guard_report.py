#!/usr/bin/env python3
"""How often each secret/shell-write guard fired, from guard_log.py's log.

Run at a rule's review date (guard_tool_input.py REVIEW_AFTER):
    python3 ~/.claude/hooks/guard_report.py [days]      # default 30

Prints counts per check, per kind, and per week. Read it against the question
the review asks: is the rule catching real mistakes, or costing a round trip
on calls that were fine? Prints no commands or values (none are logged).
"""

from __future__ import annotations

import collections
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guard_log  # noqa: E402


def main() -> int:
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    since = (dt.datetime.now() - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
    rows = []
    try:
        with open(guard_log.PATH) as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("ts", "") >= since:
                    rows.append(r)
    except FileNotFoundError:
        print(f"No log yet at {guard_log.PATH}.")
        return 0
    if not rows:
        print(f"No guard firings in the last {days} days.")
        return 0
    print(f"Guard firings, last {days} days ({rows[0]['ts'][:10]} → {rows[-1]['ts'][:10]}): {len(rows)}\n")
    by_check = collections.Counter(r["check"] for r in rows)
    for check, n in by_check.most_common():
        print(f"  {check:<22} {n}")
        kinds = collections.Counter(
            " ".join(f"{k}={r[k]}" for k in ("kind", "ext") if r.get(k)) for r in rows if r["check"] == check
        )
        for k, m in kinds.most_common(8):
            if k:
                print(f"      {m:>5}  {k}")
    print("\nPer ISO week:")
    weeks = collections.Counter(
        (dt.date.fromisoformat(r["ts"][:10]).strftime("%G-W%V"), r["check"]) for r in rows
    )
    for (w, c), n in sorted(weeks.items()):
        print(f"  {w}  {c:<22} {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
