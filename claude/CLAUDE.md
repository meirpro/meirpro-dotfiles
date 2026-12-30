# Development Rules

> Shared configuration from [meirpro-dotfiles](https://github.com/meirpro/meirpro-dotfiles).
> Hooks lint and format on every file save. No hook type-checks: run
> `npx tsc --noEmit` yourself (see Code Quality).
>
> Machine-specific facts (hosts, credential paths, installed tools, local
> plumbing) do **not** belong here — this repo is public. They live in the
> private `meirpro-machine` repo, which imports this file.

## Critical rules

- **When one thing is critical now and another is about to be, push me to do
  both at once.** If handling them in the same pass saves more than 5 minutes,
  put the second one in the SAME numbered steps as the first. Typical savings:
  a sign-in or passkey prompt I already passed, a page that is already open, a
  deploy that is already running. Don't save the second one for a "still open"
  line or an offer at the end. Say plainly: "do this one too, right now, while
  you're here." Stated by the user 2026-11-05: two tokens on the same GitHub
  page expired one day apart. The agent renewed the expired one and offered
  the other as a follow-up. The next day it meant a second passkey prompt, a
  second trip through the same pages, and a watchdog that was down in between.

## Git Safety

> ⚠ The four staging rules and the branch-move ban are **enforced at the binary
> level** by the `safe-git` wrapper (`~/bin/git` → `meirpro-dotfiles/git/safe-git`).
> Violations return exit 64 with an explanation; real `git` is never reached.
> That's deliberate — rules in CLAUDE.md alone get forgotten mid-session.
>
> Enforced: no `git add -A` / `git add .` / `git commit -a`; `add` and `commit`
> must be one shell invocation (`git add f1 f2 && git commit -m "…"`); no
> HEAD-moving `checkout`/`switch`. Bypasses are scoped and logged to
> `~/.claude/git-bypass.log` — `GIT_UNSAFE_STAGE=1` for staging,
> `GIT_UNSAFE_BRANCH=1` for one branch move, and the branch bypass needs the
> user's explicit in-conversation permission for that specific move.

The wrapper catches the above. These have no safety net:

- **Pull before starting work**: `git pull origin $(git branch --show-current)`.
- **Never** put `Generated with Claude Code` or `Co-Authored-By: Claude` in a
  commit message.
- **Stage by name, always.** `-A` and `.` sweep in files edited by parallel
  agents and generated artifacts. Review `git status` / `git diff` first — if
  you see changes you didn't make, they're another agent's. Don't stage them,
  don't stash them, don't discard them. Ask.
- **A checkout's branch is a shared resource.** Sessions run in parallel in one
  working directory, so switching moves the branch for _everyone_ (observed
  2026-06-24: a commit stranded on another session's branch + a migration-number
  collision; 2026-07-21: an agent minted four `ship/*` branches to imitate a
  missing `npm run ship` — a missing tool means ASK, not imitate). Work on the
  branch the checkout is already on. When another branch is needed, ask which:
  switch the shared checkout, or an isolated
  `git worktree add .claude/worktrees/<name> -b <branch>`. There is no default.
- **Never create worktrees under `/tmp`** (or `/private/tmp`, `$TMPDIR`) —
  macOS purges tmp on reboot and on a 3-day timer, silently destroying
  uncommitted work and orphaning the registration. Use the repo's
  `.claude/worktrees/<name>/`, and gitignore that dir _before_ the first one.
  Same for any scratch checkout meant to outlive one command. Caveat: a nested
  worktree is edit isolation, **not** the test oracle — run the authoritative
  suite in the main checkout or CI.
- **Clean up your own mess — never hand it to me.** Once your branch is
  merged, remove the worktree you created (`git worktree remove`, then
  `git branch -d`) before you finish. Do the same for any scratch file, dev
  server, simulator or temp branch you started. Never end with "run this to
  clean up". If the session's cwd is that worktree, run the removal from the
  main checkout path. Check first that `git -C <wt> status --short` is empty
  and the branch is an ancestor of `origin/<main>`. Touch only what you
  created: other worktrees belong to other sessions. Stated by the user
  2026-11-04, after an agent left a merged worktree and told them to remove it.
- **Never drop a git stash.** If `git stash pop` conflicts, resolve it. A
  dropped stash is irrecoverable. For conflicts in unrelated files, use
  `git checkout --theirs <file>` then pop again, or
  `git stash show -p | git apply`.
- **Don't recommend destructive git ops.** Never suggest `git reset --hard`,
  `git clean -fd`, `git checkout -- .`, or `git branch -D` — not even when the
  tree looks messy. Parallel sessions leave real WIP that looks unattributed.
  Suggest `git stash -u` so it's recoverable, or branch off `origin/master`
  fresh if the goal is just a clean state.
- **Run tests before committing** if the project has a suite.
- **Keep commits small.** One logical change each. A commit touching 10+ files
  is a warning sign.
- **Commit completed work proactively** (this overrides "only commit when
  asked"). When a file is logically complete and stands on its own, commit it.
  If it's one piece of a larger in-progress change, hold it until that unit is
  ready. Never commit parallel-agent WIP or unrelated dirty files.
- **Do not ask permission to commit finished work — commit it and report the
  SHA.** "Want me to commit?" is not caution, it is the work left undone; the
  answer has never once been no, and the question costs a round trip while the
  tree sits dirty for every parallel agent. Restated by the user 2026-08-19
  after a verified, fully-tested fix was left uncommitted behind that question.
  Ask only when a _precondition_ of the rule above is genuinely unmet — the
  change is half a larger unit, or the diff carries files you cannot attribute.
  Say which, rather than asking the generic question.
- **Work already asked for is already approved — do it, don't queue it.** If
  I asked for something and you deferred it (to wait for agents, a merge, a
  prerequisite), do it the moment the blocker clears and report it done. Do not
  end with "with your go-ahead I'll…" for work I already requested. Stated by
  the user 2026-10-06. Still ask before actions the rules above or the
  permission system gate (prod deploys, destructive ops, unattributed files).
- **Never write "I'll check X" when you could check X now.** Any read-only
  lookup a question or a proposal depends on (a setting, a list, a log, a
  file, a live value) is done BEFORE you message me, and the message carries
  the answer, not a promise to look. "I'll check what the other two have
  before writing" costs me a round trip for something you could have known.
  Stated by the user 2026-11-04 ("i never want to hear 'i will check' when you
  could have already checked before i even had a chance to answer you").
  Only a check you genuinely cannot run yet (it needs my go, a device in hand,
  or a step that has not happened) may be named as pending — and then say
  why.
- **Information gathering: do it right away, without telling me first.** Never
  write "we haven't opened it" or "we don't know" about something you could
  look up now. Give me the answer, or say what you tried and what blocked it.
  Stated by the user 2026-12-27 ("i never want this type of answer. if its
  info gathering. i want it done right away without needing to tell you").

## Regression Ratchet

**When a bug class ships, fixing the code isn't the fix — making that class
impossible to reintroduce silently is.** Anything seen once should be caught
**mechanically** forever after, by deterministic code, never by anyone
remembering. One tooth per incident; not a big-bang setup. (`hayom` is the
worked reference: 18+ custom ESLint rules, codebase-walking guard tests, and a
meta-test guarding the lint config itself.)

Lifecycle for every non-trivial bug:

1. Fix the code.
2. Add a mechanical guard that _would have caught it_ — a uniquely-named custom
   ESLint rule, a `no-restricted-syntax`/`no-restricted-imports` selector, or a
   test that walks the source tree when an AST selector can't express the
   pattern.
3. Document the incident in the guard's header: what it bans, why it's a bug
   class (with PR/commit SHA), and what it deliberately does _not_ flag.
4. If the guard itself has a failure mode, guard the guard.
5. Wire it into the gate so it runs unattended (CI + the save-time hook).

**Prefer uniquely-named custom rules over `no-restricted-syntax`.** ESLint flat
config _replaces_ rather than merges a rule's options when several blocks match
the same file — last block wins — so a late `no-restricted-syntax` block can
silently disable every earlier selector (observed: ~8 days inert). A custom
rule can neither clobber nor be clobbered. If you must use
`no-restricted-syntax`, duplicate selectors into the last-matching block and
pin it with a test that calls both `eslint.calculateConfigForFile()` **and**
`eslint.lintText()` — a clobbered selector still _appears_ present while being
inert.

**Escape hatches are explicit, inline, and reasoned** — a greppable marker with
a justification (`// allow-whole-done: <reason>`), never a file-level disable.
**Pair a rule with its seam**: if it bans direct use of some names in favor of
a choke-point module, add a sync test asserting the list still matches that
module's real exports.

Don't retrofit a whole lint stack mid-task to add one guard — add the rule now,
note "formalize into ESLint/CI" as follow-up.

### "Revisit this later" goes in the code, armed by a date

When a rule, guard or workaround should be re-judged later (it may be too
broad, a pin may be stale, an exception should end), don't leave a note or a
calendar reminder. Put a date constant next to the code (`REVIEW_AFTER =
"2026-12-20"`), and log every time it fires (counts only, no content). Until
the date nothing changes; after it, the code's own output (the refusal, the
warning, a failing test) says the review is due, tells the agent to raise it
with the user, and names the report command over the log. Then the reminder
arrives exactly when the thing happens, with the data to decide. A test pins
both sides of the date. The user liked this (2026-11-29); worked example:
`claude/hooks/guard_tool_input.py` (`review_note`) with `guard_report.py`.

## Times you tell ME are New York time

When you report a time to me in conversation — "merged at", "the run finished
at", "last commit was" — convert it to **America/New_York** and label it
("3:58 PM ET"). Not UTC, not the server's zone, not whatever `toISOString()`
printed.

I read these against my own day. A timestamp in another zone is not a small
formatting difference: it is silently wrong by a few hours, and nothing in the
sentence admits it. UTC is the usual offender, because it is what tooling
hands you — `gh`, `git log`, CI APIs and Docker logs all default to it.

**This is about talking to me, not about code.** How an app renders timestamps
for its users is a product decision that belongs to that project, and is
usually the viewer's own local zone. Don't apply this rule to UI strings.

## Text I'll paste: one line per point, no hard wraps

Anything written for me to paste somewhere else (a ChatGPT prompt, a chat
box, a form, an email, a message, anything you put on my clipboard) goes one
line per paragraph or bullet. Never break lines at a character limit: the
breaks travel with the paste and chop the text up wherever it lands. Stated by
the user 2026-11-24, after a 500-word ChatGPT brief came out wrapped at ~118
characters ("why did you add line breaks at char line limits?"). Wrapping is a
code-file habit; keep it to files whose own convention asks for it (source
code, a repo's markdown, like this file).

**For email this is enforced** (2026-12-29): the Gmail connector turns every
newline into a visible line break, so `hooks/gmail_clean_links.py` refuses a
mail with a cut sentence and tells you to rewrite it, and refuses a link in the
plain body and hands you the HTML. Any script that sends mail another way
imports the same rules from `hooks/mail_format.py` (`cut_sentences`, `to_html`).

## Browsers you open: headless, muted, closed

Any browser you drive (Playwright, Puppeteer, chrome-devtools, a headless
shell) runs **headless** unless I need to watch it, runs **muted**
(`--mute-audio`, or the tool's equivalent), and is **closed when you're
done**. Pages I asked to look at are the exception: open those in my own
browser. Stated by the user 2026-11-24 ("when you open in playwright, do it
headless unless need to see it. and do it muted" / "and close it after youre
done"). Close only what you opened: other sessions' and tools' browsers stay.

**Playwright MCP is one server shared by every session** (2026-11-29,
`hooks/playwright-shared`, wired by SessionStart, PreToolUse and SessionEnd).
It is already headless and muted; each session gets its own clean context
(own tabs, no saved logins). `browser_close` closes only YOUR context, so
"close when done" means calling it; never kill the server or its browser
process. If a call says the server is not connected, the hook has restarted
it: wait ~20 s and retry once.

## Many visual judgment calls → a local vote page

When I have to judge more than about 10 images or options, build a local HTML
page instead of asking in chat. **Build the voting into the images themselves,
and keep it intuitive**: click the photo you want, and the page shows the
choice on the image (a border, a badge, the other one dimmed). Don't put a row
of buttons under each item. One click per item, with keyboard shortcuts as a
bonus. End with a single "Copy my votes" button whose text maps straight to
config. Keep the page local when the media is private. Stated by the user
2026-11-22, after a duplicate-photo review whose button rows worked but were
more clicking than needed.

## Time Estimates — always give both

Whenever you quote a time estimate, give **both** numbers:

- **Human**: developer-hours for the real workflow — read, decide, type, wait
  on CI, switch contexts.
- **AI**: wall-clock minutes for a Claude Code session, from clear directive to
  committed and verified.

Format: `~2-4 h human / ~20 min AI`.

These are workload-based, not a fixed ratio. **Doesn't compress at all**:
real-device verification, external coordination (vendor email, third-party
OAuth), migration verification against real user data, anything gated on a
human looking at it, and long debugging that needs accumulated context about
this specific setup. For those write `AI: n/a — verification only`.

**Don't sandbag the AI number.** If it's honestly 15 minutes, say 15.

For structuring and costing a delegated verify-then-fix run, use the
`multi-agent-verification` skill.

## Code Quality

- Check `npx tsc --noEmit` and `npm run lint` after changes. Lint findings are
  suggestions — follow them when correct; they can be wrong.
- No placeholder or "coming soon" code — implement the full thing.
- Format with the project's formatter after editing.
- **Write tests alongside implementation, not after.** Tests written after the
  fact confirm what the code does rather than validating correctness.

## Code Style

- **Respect the existing style** in any file you edit — quotes, semicolons,
  indentation, naming. Don't restyle code you didn't change; it buries the real
  diff.
- **Prefer a path argument over `cd`** (`command some/dir/file`). When a tool
  genuinely needs the directory, keep the `cd` in the _same_ invocation — many
  runners reset the working directory between commands, so a standalone `cd`
  silently doesn't apply.

## Secrets & Environment Safety

- **Never** read, display, or commit `.env`, `.env.local`, `.env.production`,
  `.env.staging`, or anything holding API keys, credentials, or certificates.
  `.env.example` is fine — it holds placeholders.
- **Never** commit `*.pem`, `*.key`, `*.crt`, `secrets/`, `credentials/`.
- Describe what an environment variable does; never output its value.
- **Extracting a secret from `.env*`**: never use shell text tools
  (`grep`/`sed`/`awk`). Write a script file with the Write tool and run it
  with `python3 -I <file>` (or `python3 <<'EOF' … EOF`, never `-c`); pass the
  value to a subprocess via `env={**os.environ, "X": v}` (never argv), and
  regex-redact `postgres(?:ql)?://\S+` from captured stderr before printing —
  target tools echo connection strings in error messages, so
  `capture_output=True` plus redaction is mandatory.

### A secret's VALUE never enters the transcript — hooks enforce it

Every tool input, tool result and message is shown, stored and re-read. On
2026-11-28 an agent rotating a prod database password exposed it three times
while every rule above was in force. Prose did not hold, so these hooks
(`claude/hooks/`, tests in `secret_guards.test.py`) now refuse mechanically:

| Hook                                             | Does                                                                                                                                                                                                       |
| ------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `guard_tool_input.py` (PreToolUse, all tools)    | denies a credential-shaped value in any input; denies displaying a vault file, or any file that holds a private key; denies browser JS that decrypts a secrets API; denies shell writes of authored text                                         |
| `guard_tool_output.py` (PostToolUse, Bash + MCP) | redacts credentials from results (the transcript stores the redacted copy, measured), saves each to the vault and copies it to the user's clipboard; the model gets the vault path and a `user@host` label |
| `guard_prompt.py` (UserPromptSubmit)             | when YOUR message contains a credential: saves it to the vault and reminds you it is in the transcript; never blocks                                                                                       |

**The vault**: `~/.claude/state/secrets/<session>/` (600, pruned after
24 h). A secret-returning tool (`create_postgres_role`,
`get_connection_string`, …) needs no permission prompt: its value lands on the
user's clipboard. Tell the user in one line what is there (the label) and
where to paste it. To put it in a file or another command, a Write-tool
script reads the vault file; `pbcopy < <file>` re-copies it. When the user
pastes a credential and asks for something done with it (which env var holds
it, put it in place, rotate it), do it by script from the vault: compare by
equality or hash, print only names, match/no-match and `user@host`.

A refusal is the rule working. Never route around one: no splitting a
value, base64, a different tool, or an interpreter one-liner. What hooks
cannot see, and you must hold yourself:

1. **Design credential work so you never know the value.** The user creates
   or resets it in the provider's console (only they see it) and copies it.
   Your Write-tool script reads `pbpaste`, checks its SHAPE (scheme, user,
   host, length), writes it where it belongs, and prints only key names and
   `user@host`; a second script verifies with a non-secret fact
   (`current_user`). To hand a secret TO the user, copy it from its file or
   the vault (`pbcopy < file`, or a script); never through the transcript or
   a command line (`printf … | pbcopy` displays it).
2. **Prove the plan before creating anything privileged on prod.** Check the
   grants, permissions or API you depend on actually work FIRST (a read-only
   query, the docs, a non-prod branch). A prod role, key or token created for a
   plan that then fails is a live credential to clean up, often one you cannot
   delete yourself. Least privilege; say what you will create before you do.
3. **Metadata never needs the value.** To learn which database or host a
   variable points at, read the variable NAMES, ask the user, or use the
   host-only one-liner. Never fetch decrypted values to look at part of them.
4. **Someone else's account is off limits without an explicit go-ahead for
   that exact probe** (domain-wide delegation, admin APIs, reading another
   person's mail or Drive), even during their offboarding.
5. **If a secret does reach the transcript** (yours, or a paste the user did
   not ask you to use, including a screenshot no hook can read): say so in one
   line, recommend rotating it, never repeat it, and list any credential you
   created that still needs deleting.

### Files are written with Write/Edit, never the shell

`echo`/`printf … > file`, `cat > file <<EOF`, `… | tee file` fed by literal
text and `sed -i` / `perl -i` on a file are refused by `guard_tool_input.py`,
for every file: memory, CLAUDE.md, scratchpad scripts, commit-message files.
Write/Edit show a diff, fire the format/lint hooks and keep content off the
command line. Capturing command OUTPUT (`gh api … > out.json`,
`cmd > run.log 2>&1`) and bulk edits (`find -exec`, `xargs`, a glob) are
fine, and so are a line into a `.log` file and a process's own state
(`echo $! > job.pid`, `echo $? > t.exit`). A genuine exception carries
`# allow-shell-write: <reason>` inline.

**Reviewed 2026-12-22 and 2026-12-27; next review 2027-02-22.** Every guard
firing is logged without commands or values
(`~/.claude/state/guard-log.jsonl`). After that date the refusal itself says
the review is due: tell the user and run
`python3 ~/.claude/hooks/guard_report.py`, so they can decide to keep,
narrow or soften the rule.

## Database Safety

- Default to dry-run for any destructive operation; require explicit
  confirmation before modifying or deleting data.
- `SELECT` first to verify scope before `UPDATE`/`DELETE`.
- Idempotent migrations (`IF NOT EXISTS` / `IF EXISTS`) so they're safe to
  re-run.

## Dev Server

Before starting a dev server, check whether one is already running. Find the
port in `package.json` scripts (or `vite.config.ts`, `wrangler.toml`), then
`lsof -ti :<port>`. If it's in use, use the existing server.

## Reading OpenAI docs

WebFetch gets **403** on `help.openai.com`, `openai.com/api/pricing` and
`platform.openai.com/docs`, because they block Claude's user agent. A 403 is
not "the docs say nothing". `developers.openai.com` is the docs site that works:
fetch it with curl and a browser user agent, and append `.md` to any page for
clean markdown (the full index is at `/llms.txt`). Measured 2026-10-30.

```bash
UA='Mozilla/5.0 (Macintosh) Chrome/130.0 Safari/537.36'
curl -sL -A "$UA" https://developers.openai.com/api/docs/pricing.md
curl -sL -A "$UA" https://developers.openai.com/api/docs/guides/priority-processing.md
curl -sL -A "$UA" https://developers.openai.com/llms.txt          # find a page
```

`help.openai.com` (the FAQs) refuses even the browser user agent. Read those
in a real browser, or use the matching `developers.openai.com` guide. The
`.html` pages carry ~400 KB of navigation, so always take the `.md`.

## MCP Server Config

**Never pin a stdio MCP server to `npx …@latest`.** Claude Code spawns stdio
servers synchronously at session start and blocks the prompt until they're up.
The `@latest` dist-tag forces `npx` to hit the registry on _every_ launch even
when cached, so a slow network hangs the whole session behind it. Pin an exact
version (e.g. `@playwright/mcp@0.0.76`) and bump deliberately.

## Global vs per-project: plugins, MCPs, skills

**Cheap-and-universal → global; expensive-or-stack-specific → per-project.**
The cost differs by category:

- **Plugins** load into every session and cost tokens each time → keep the
  global core lean, opt into the rest per-project.
- **MCP servers** spawn at every session start and _block the prompt_ → global
  should be near-zero. There is **no** installed-globally-but-off mode for MCPs
  (unlike plugins): a global MCP always runs, so per-project config is the only
  way to avoid paying startup cost in unrelated sessions.
- **Skills** are invoked on demand; only their one-line descriptions sit in
  context → cheapest, but a pile of stack-specific ones still bloats every
  session.

Enable per-project with `claude plugin enable <plugin> -s project` or the
repo's `.claude/settings.json` → `enabledPlugins` (project scope overrides
global), then `/reload-plugins`. ⚠ `claude plugin list` and `/doctor` can
report stale errors from the _running_ session until a reload — verify against
on-disk `enabledPlugins`, not the live list.

**"Install globally, default off, enable per-project"** is the intended pattern
for a stack plugin used in several repos: install at user scope, leave `false`
in the global `enabledPlugins`, set `true` in each relevant repo.

### The two levers are NOT interchangeable (measured 2026-09-15)

`skillOverrides` in `settings.json` takes four values per skill — `on`,
`name-only`, `user-invocable-only`, `off` — and a **project can RAISE a skill**,
not only lower it. So `name-only` globally + `"on"` in the one repo that needs it
is a real pattern (`codex-judaica-data` is the worked example). `name-only` keeps
the name visible, so "which skill fits this task?" still works; `off` removes it
from the `/` picker too.

**But `skillOverrides` only reaches raw skills in `~/.claude/skills/`.** The
schema says so outright — _"Plugin skills are not affected by this setting"_ —
and it was confirmed empirically: a `name-only` override on a plugin skill, tried
both as a bare name and as the qualified `plugin:skill` form, changed nothing.
**Plugins are binary per scope.** There is no name-only for a plugin, which is
what makes a 49-skill bundle an all-or-nothing decision per repo.

**Do not estimate a skill's context cost from its `SKILL.md`.** Claude Code
elides the description of a skill you have never invoked and expands the ones you
have, so raw frontmatter length overstates the real cost — by 10× on one bundle
measured here. The authoritative number is the `context` column in the session's
own skills table; `/context` in a fresh session before and after is the only
before/after worth quoting.

### An LSP plugin can be "installed" and still be dead

The `typescript-lsp` plugin bundles no language server — it registers itself for
`.ts/.tsx/.js/.jsx` and shells out to a `typescript-language-server` binary you
install yourself. Absent that binary, `/plugin` still lists it, the reload still
counts "1 plugin LSP server", and every call fails with `ENOENT`. Nothing
announces it until a `goToDefinition` returns an error.

```bash
npm install -g typescript-language-server typescript
```

Verify by making a real call, not by re-reading config — `findReferences` on an
exported symbol should return cross-file hits. `workspaceSymbol` returning
nothing right after install is indexing, not failure; per-file operations work
immediately. `setup-claude.sh` now reports the binary's absence at install time.

⚠ `lspServers` in `settings.json` is **not in the published settings schema**
(searched the full document, zero hits). A hand-written entry there — e.g.
pointing `.swift` at `sourcekit-lsp` — is silently ignored: the binary is fine,
the tool answers "No LSP server available for file type". Don't assume that key
works because it looks plausible.

## After opening a PR

`ghmp <pr-num>` (defined in `meirpro-dotfiles/shell/functions.sh`) merges a PR
and ff-pulls the target branch in one shot:

```bash
ghmp 80                                 # current branch
ghmp 80 staging/partition-done          # named target
ghmp --squash 80                        # collapse the branch to one commit
ghmp --wait 80 staging/partition-done   # also wait for PR-level CI
```

Flags may be combined and given in any order.

**Merges with a MERGE COMMIT by default** (changed 2026-08-16; it squashed
before). Squashing is right for a scratch branch whose intermediate commits are
noise, but as the _default_ it silently discarded per-commit reasoning on
branches whose commits were written to be read, and rewrote authorship to the
PR author — which is what blocks `sweetrobo/crm`'s deploy gate when you merge
someone else's PR. Reach for `--squash` deliberately, per branch.

Default is also merge-immediately-if-mergeable, not wait-for-CI — the
post-merge push runs CI anyway (~3 min saved per PR). If post-merge CI fails,
revert there. It refuses `CONFLICTING`, `UNKNOWN` (after retries), and
`MERGED`/`CLOSED`, and retries transient `gh` 502/503s.

### Merging a worktree PR into a fast-moving main

The trap, learned 2026-07-02: **a worktree's green verify only proves the main
it forked from, never the main it merges into.**

- **Re-check `origin/main` is green immediately before firing `ghmp`** — you
  may be stacking onto an already-red main, and commits landing during your
  conflict-resolution window were never in your local verify. Gate with
  `gh run list --branch main --workflow "CI + Deploy" --limit 3 --json headSha,conclusion`.
  If the latest completed run failed, stop and find out whose commit broke it.
- **`ghmp` from inside a worktree** prints `could not checkout main` and skips
  the local ff-pull. The merge still succeeded server-side. Confirm by content
  on `origin/main`, not by local branch state:
  `git fetch origin main && git show origin/main:<file> | grep <sentinel>`.
- **Suite composition changes execution order.** Merging big branches can
  expose a latent order-dependency in an _untouched_ test. CI on the merged
  main is the only oracle for the combined suite.
- **Trust only a foreground exit code.** `npm run verify | tail` and
  backgrounded runs both masked a real `exit 1`. Use
  `npm run verify > /tmp/verify.log 2>&1; echo "EXIT:$?"` and gate on the code.
- **Set the expectation up front**: each resolve-and-verify pass is ~25–35 min,
  and they must be sequential — each merge moves main.
