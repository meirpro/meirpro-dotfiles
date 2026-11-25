---
name: goal-text
description: Use when the user asks for goal text, a /goal condition, "set a goal and run to completion", text to paste into /goal, or wants a new session or agent to keep working unattended until something is done.
---

# Goal text for `/goal`

## What `/goal` is

`/goal <condition>` keeps a Claude Code session working until the condition holds. After every turn a separate small model reads **the condition and the conversation so far** and answers met / not yet / impossible. It runs no commands and reads no files, so it can only believe what Claude has shown in the conversation. The condition is also the first turn's instruction. Source: https://code.claude.com/docs/en/goal.md (re-read it if this skill is more than a few months old or the user says the feature changed).

Facts that shape the text:
- **4,000 characters at most.** One goal per session; a new one replaces it.
- No turn or time cap unless the condition has one ("or stop after 20 turns").
- It does not change the permission mode: unattended turns need auto mode.
- `/goal` alone shows progress; `/goal clear` stops it.

## The text is these parts, in this order

0. **Look first.** Read enough of the project to name the real commands, paths and counts the proofs will cite (the test command, the build command, how many files). If the project is not on this machine, write from what the user said and say so in your reply.
1. **The end state, as a fact.** One sentence saying what is true when the work is done. Start with the thing, not a verb to Claude and not the word "goal": "All 40 tests under services/checkout/test/integration pass 20 times in a row…", not "Goal: fix the flaky tests" or "Make the tests stable".
2. **The proofs, shown in the conversation.** For each part of the end state, what Claude prints so the evaluator can see it: the command and its exit code, a count, a table, a path, another agent's report quoted in full. Number them, and keep to about six: more than that belongs in the brief as a checklist the condition points to ("every item in <path> is shown done"). For a measure that wobbles between runs (Lighthouse, timings, flaky suites) say how it is taken (a median of 5, 20 runs in a row) and whether any slack is allowed. If a proof needs a threshold (a pass count, an error percentage, a score), pick it and then tell the user in your reply which numbers you chose and why: they did not ask for them.
3. **What must not change on the way.** The constraints that matter: files or APIs left alone, no test deleted or skipped, nothing paid for, where the work lives. Say what counts as done for an item that cannot be finished ("…or is listed with its cause and what was tried"), so one impossible item does not keep the session running for ever.
   Where the user has not said which branch or folder, do not pick one inside the condition: ask, or name your choice in the reply as needing their yes.
4. **Where the long version is.** If the work needs more context than fits (what to read, how to build it, working rules), write that to a brief file in the project and have the condition say "first read <absolute path>". The condition stays the checkable part; the brief holds the rest.
5. **A stop clause, only if the user wants a bound.** Ask or offer it in your reply; do not add one silently.

One paragraph of plain sentences: absolute paths, no markdown, no line breaks (it is pasted into a prompt). No "how to work" procedure in the condition: put method in the brief.

## Before you hand it over

- Count it: `wc -m < goal.txt` (characters, not bytes). Over 4,000 is refused; aim under 3,000 so the user can edit.
- Read it as the evaluator: for every clause, could a model that sees only the transcript tell whether it holds? If a clause can only be checked by opening a file or running something, turn it into "…and X is shown in this conversation".
- Save it in the project (`goal.txt` beside the brief) and put it on the clipboard: `pbcopy < goal.txt`, then `pbpaste | wc -m` to confirm. If the project is not writable from here, save it in the scratchpad, say where, and leave the brief pointer out.
- In your reply: say it is on the clipboard and how long it is, how to use it (`/goal ` then paste, in auto mode for unattended runs), list the proofs in a line each, name any threshold you invented, and say there is no stop clause unless they want one. The clipboard is the delivery: "give me the goal text" is answered by copying it, and the text is printed in the reply only when the user asks to see it.

## Example

User: "our checkout service's flaky integration tests, about 40 under services/checkout/test/integration, a dozen fail in CI now and then; make them stable, don't touch the public API; give me goal text."

```
All integration tests under /repo/services/checkout/test/integration are stable, and these are shown in this conversation: (1) the CI command for that suite run 20 times in a row with every run's exit code 0, printed as a numbered list; (2) a table of each test that was flaky with its root cause, its fix and its commit; (3) the test count before and after, equal; (4) `git diff --stat main` showing no change to the service's exported signatures, routes or message formats, and the type check and lint commands with exit code 0. No test is deleted, skipped, retried or given a weaker assertion. A test whose cause is outside this repo is listed with what is known instead of being worked around. First read /repo/services/checkout/test/GOAL-BRIEF.md.
```

Reply to the user: "On your clipboard (742 characters). The 20-in-a-row is my number; say if you want more or fewer. No stop clause."

## Common mistakes

| Mistake | Instead |
|---|---|
| A brief with headings, 8,000 characters, pasted as the goal | The condition under 4,000; the brief in a file it points to |
| Starts "Goal:" or with an order to Claude | Starts with the end state as a fact |
| "Tests pass" with no shown proof | "…with the command and exit code shown in this conversation" |
| A "how to work" section inside the condition | Method goes in the brief |
| A score or threshold the user never asked for, unexplained | Keep it if it makes the check concrete, and name it in the reply |
| Wrapped lines, markdown bullets | One paragraph |
| Ten or more proofs squeezed into the condition | About six in the condition; the full checklist in the brief |
| Proofs citing commands you never looked up | Read the project first; cite its real commands |
