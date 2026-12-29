---
name: testing-as-your-users
description: Use when you want to know whether real people can get a job done with a product (an app, a website, a machine's screen) before they get it, or why they get stuck, call support or give up. Also for "role-play my users", "test this as a customer", "would an owner understand this", and before or after a redesign of a setup, settings or repair flow.
---

# Testing as your users

A pretend user finds what the builder can't see, but only if they **know nothing the real person wouldn't, and stop where the real person would stop**. A tester who has read the code, or who pushes on "to see the rest", reports success the real user never gets.

## 1. Write the goal, before opening the product

Fill in `goal.md` and show it to the product's owner. Take what they already told you as confirmed; ask only for what is missing.

| Field | What it holds |
|---|---|
| Jobs | 2 to 4, in the user's words. Always include the job they come back for later (a small fix, a changed part), not only the first setup |
| Done | For each job, a fact checked **outside** the screen: a file, a database row, the ink on the card. Never "it says Saved" |
| Start | The exact state each job starts from, and the command that makes it |
| Must not happen | Damage, lost data, money |
| People | Who really does this job. Vary how technical they are, how rushed, and what they know of the product. No ages or hobbies that change nothing |
| Bench | The named test device or address. Never a live one |

## 2. Build the bench

- `scripts/seat.mjs` is all a person may touch: it shows the screen as a picture, presses at a spot, and logs each step (Android and web; its header has the commands).
- `hands`: a small program for what is not on the screen (look inside, change the part). It says only what a person there could see.
- `judge`: a program only you run. It answers Done with facts. Try it on a good and a bad state first.
- Walk the way in once yourself: does the product open, stay open, and start the way a real one stands? A bench in a false state costs you a whole person.

## 3. One fresh agent per person per job

Reset the start state, make a run folder with its `seat.json`, then start a **new** agent with only [person.md](person.md) filled in. No fork: a fork knows what you know. Never play a person yourself, and never let one agent play two. One screen means one person at a time.

Leave out of the prompt: page names, where the fault is, what you suspect, that others got stuck.

An agent also loads the project's `CLAUDE.md` and notes by itself. If those explain the product's screens, start the person from an empty folder; if you can't, say so under Conditions.

## 4. Judge, then look

Run `judge` after each person ends. Then read their `steps.jsonl` and pictures. The result comes from this table, not from the person:

| Result | They said | The judge says |
|---|---|---|
| Reached | done, no help needed | done |
| Barely | done, but guessed, went round or nearly quit | done |
| Partly | done or not | some of it |
| **Fooled** | done | **not done** (the worst: nobody calls for help) |
| Stuck | stopped, or would call support | not done |

If the bench caused the trouble (a simulator's timing, a missing part), run it again or mark it. It is not a finding.

## 5. Report

One page, in this order:

1. The table: Who, What they wanted, Result, What happened (one sentence, their words where they are good).
2. At most five problems, worst first: the picture, what the person thought, one fix.
3. What works and should stay.
4. Conditions: bench, version, one line on what this can't show (a handful of pretend people finds places to get stuck, not how many will).

Change nothing in the product until the owner has seen it.

## 6. After the fixes

The same jobs, start states and judge, with **new** agents. Put the two tables side by side.

## Signs it is going wrong

- "I took the braver choice so the later pages got tested": the person stopped there. That is the result. Test the later pages as another job.
- "All three got there in the end": check who would have.
- The tester says "node", "endpoint" or a file name the screen never showed.
- A person used `uiautomator`, the page source or the repo.
