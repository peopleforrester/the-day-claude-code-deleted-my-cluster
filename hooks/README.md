# Hooks: install this on your own machine

**Synced from the live working configuration on 2026-11-13, at
`peopleforrester/llm-coding-workflow` commit
[`2255e69`](https://github.com/peopleforrester/llm-coding-workflow/commit/2255e69df0c4877418bdc7074562aeff384ce6b5),
which lands llm-coding-workflow#482.** That issue brought the SIGPIPE fixes
made here first back into the live hooks, and its parent commit `a8a8072`
(llm-coding-workflow#481) brought back the `pre-push` secret-scan fix. At that
commit the attribution library, the post-compaction re-anchor and the `pre-push`
secret scan here match the live ones. `2255e69` was on the workflow repo's
`staging` branch on 2026-11-13, waiting on its gate before `main` fast-forwards
to it.

The full set was first synced on 2026-09-10 and verified against the agent's
published hook reference the same day; the event list below dates from then.
If you are reading this much later, check before trusting the event names: this
surface moves fast, and the version of this file before that was four months
stale and wrong about it.

`check-commit-message.sh` and `lib/extract_commit_message.py` are one step
later, at llm-coding-workflow commit
[`e400946`](https://github.com/peopleforrester/llm-coding-workflow/commit/e400946d89bf01826b13a1c47de9f41d415a38af)
(llm-coding-workflow#516), also on that repo's `staging` on 2026-11-13 (#50).
The helper is the live one apart from its header comment, and the hook calls it
as the live hook does, passing the tool call's `cwd`; see the defect below. The
rest of that hook is not resynced: it still answers only the `Bash` tool and
prints its issue-link warning to stderr, where the live one also reads Gemini
CLI's `run_shell_command` and sends the warning as `additionalContext`.

The live hooks that read the host they run on (the safety-net installer, the
inbox, the per-repo objectives) are not published, so `session-start.sh` here
carries the live re-anchor without them. Its resume line names
`/continue-work`, as the live one does since the `continue` skill was renamed
on 2026-11-28 (`/continue` is a Claude Code built-in alias of `/resume`); the
rest of the script is still at `2255e69` (#59).

These are the actual scripts behind [`docs/the-framework.md`](../docs/the-framework.md)
and the talk. Paths, hostnames and usernames are replaced with `$HOME`, `$USER`
and neutral placeholders; read each script before running it.

You already know CI. The extra for AI agents lives here.

## Layout

```
hooks/
├── claude-code/   agent lifecycle hooks
│   └── lib/       check-ai-attribution.sh and extract_commit_message.py,
│                  both used by check-commit-message.sh
└── git/           pre-commit + pre-push (tiered local enforcement)
../workflows/      ci.yml (defense in depth for anyone without local hooks)
```

## Read this before copying anything

Three things changed since the first version of this material, and all three
matter more than the scripts themselves.

### 1. There are 33 lifecycle events, not 8

The set below is what these scripts use. It is a small slice. The events worth
knowing about for enforcement work, which did not exist in the earlier material:

| Event | Why it matters |
|---|---|
| `PermissionRequest` | Fires when a call needs a permission decision, so a policy layer can answer it. Note it does **not** honor exit code 2; it needs a JSON decision. |
| `PermissionDenied` | Fires when auto mode denies a call. Good audit surface for what the agent tried. |
| `ConfigChange` | **Blocks a configuration change mid-session**, which closes the "agent edits its own guardrails" hole. Note the exception: it cannot block `policy_settings`. |
| `PreModelSwitch` | Blocks a model switch. |
| `SubagentStart` | Spawn-time control, not only stop-time. |
| `PostToolUseFailure`, `PostToolBatch` | Separate the failure path and the parallel-batch path from the success path. |
| `InstructionsLoaded` | Fires when a CLAUDE.md or rules file loads. |
| `WorktreeCreate` | Aborts on **any** non-zero exit, unlike every other event. |

### 2. A hook is not necessarily a shell script any more

`type` now takes:

| `type` | What decides | Deterministic? |
|---|---|---|
| `command` | your shell script | **yes**, the harness enforces the verdict |
| `http` | a remote endpoint | only as much as that endpoint is |
| `mcp_tool` | an MCP tool call | depends on the tool |
| `prompt` | a model, Haiku by default | **no** |
| `agent` | a subagent | **no** |

Every script here is `type: command`, deliberately. If you are building
guardrails, know that choosing `prompt` or `agent` puts a probabilistic judgment
in the enforcement path, which is the exact thing this talk argues against. That
is sometimes the right call. It should be a decision, not an accident.

### 3. The output contract is structured JSON

Exit codes still work (`0` fine, `2` blocks, anything else is a non-blocking
error) and every script here uses them. The richer form is JSON on stdout:

```json
{
  "hookSpecificOutput": {
    "hookEventName": "PreToolUse",
    "permissionDecision": "deny",
    "permissionDecisionReason": "Command not allowed"
  }
}
```

`PreToolUse` also accepts **`updatedInput`**, which **rewrites the tool call**
instead of only allowing or denying it. In Kubernetes terms the earlier material
described a validating admission controller; a mutating one is now available too.

Config also gained an `if` filter, so the script no longer has to re-parse the
command to decide whether it cares:

```json
{ "type": "command", "if": "Bash(git *)", "command": "..." }
```

## 1. Agent lifecycle hooks, to `~/.claude/hooks/`

| Script | Event | Purpose | How it is bypassed |
|---|---|---|---|
| `session-start.sh` | SessionStart | Detect pending work in `PROJECT_STATE.md` plus uncommitted changes and report them. On `source: compact` it also prints the re-anchor block: repo, branch, recent commits, dirty files, next step, and where the rules live | Advisory. The model can ignore what it reports, and drift again right after |
| `check-commit-message.sh` | PreToolUse (Bash) | Block a commit whose message carries AI attribution | `--no-verify`; `core.hooksPath=/dev/null`; committing without the CLI; a command shape its parser does not read (see the defect below) |
| `block-sensitive-files.sh` | PreToolUse (Edit\|Write) | Exit 2 on writes to `.env`, `*.pem`, `*.key`, `id_*`, `*credential*`, `*secret*` | A `Bash` redirect writes the same file without touching Edit or Write. Pattern evasion |
| `enforce-prd-issue-first.sh` | PreToolUse (Edit\|Write) | Require a tracking issue before a spec file is created | Same Bash-redirect gap |
| `validate-file.sh` | PostToolUse (Edit\|Write) | Ruff and yamllint on every write | Post hoc. The write already happened. Non-Python, non-YAML files skip |
| `check-aboutme.sh` | PostToolUse (Edit\|Write) | Warn when a file is missing its `ABOUTME:` header | Warn only |
| `check-rule-frontmatter.sh` | PostToolUse (Edit\|Write) | Validate frontmatter on rule files | Warn only |
| `cascade-decision-check.sh` | PostToolUse (Edit\|Write) | Flag edits that should have been recorded as a decision | Warn only |
| `auto-test-on-stop.sh` | Stop | Run the project's tests when a turn ends | Non-blocking. Failures do not roll anything back |

### A defect worth studying, in `check-commit-message.sh`

The script tries to scan only the commit message rather than the whole command.
As synced on 2026-09-10 it kept the first heredoc delimiter it found anywhere in
the command and scanned that heredoc's body. A common shape is a file write
followed by a commit:

```bash
cat > notes.md <<'EOF'
...file content...
EOF
git commit -F - <<'MSG'
message
MSG
```

The delimiter resolved to `EOF`, the **file-writing** heredoc, so the file body
got scanned and **the real commit message was never examined**. That is a
bypass, and it was invisible: the hook reported success. (Had both heredocs
used `EOF`, it would have read both bodies, by accident rather than design.)
The same pattern-matching blocked commands that ran no git at all, because the
words `git commit` appeared in a heredoc body as documentation.

The live configuration fixed this in `peopleforrester/llm-coding-workflow#154`, and the copy here
was resynced to it on 2026-10-31 (#38). The extraction moved into
`lib/extract_commit_message.py`, which walks the command line by line and tracks
where each heredoc body starts and ends. A line is shell or body, only a shell
line can carry the `git commit`, and only a heredoc opened by that invocation is
its message.

Resyncing turned up more of the same, and the copy here got ahead of the live
one, with every shape tested in `tests/test_hooks.py`. The live helper read a
`-m` from the start of the commit's line, so `git stash push -m "wip" && git
commit -m ...` scanned `wip`, a regression the old script did not have. Both
read only the first `-m`, while git joins every `-m` into the message. Neither
read `git commit -am "..."`, `-m"..."` or `--message "..."`, and neither saw
`git -C <path> commit` as a commit at all; each passed unscanned. (The live
helper did fix one more: the old script cut a `-m` message at its first
apostrophe.)

A line-based walk still had two holes, and the live set closed both by
rewriting the helper as a small shell lexer, which the copy here now is (#50).
It read any line outside a heredoc as shell, so a `gh issue create --body`
whose quoted text reproduced a `git commit -m "..."` was blocked as a commit,
and it took every `-m` from the commit on, so `git commit -m x && gh issue
comment --body '-m "..."'` scanned the comment as the message
(llm-coding-workflow#360). The lexer gives quotes, heredocs, substitution and
separators their real extent, splits the command into simple commands, and
takes the message only from a `git commit` command's own `-m`, `--message` and
`--trailer` values and its own stdin. And a `-F <file>` message was never read,
so attribution in a message file passed; the helper now reads the file from
disk, resolved against the tool call's `cwd` (the hook passes it with `--cwd`)
and any `git -C` (llm-coding-workflow#516). llm-coding-workflow#483 checked the
lexer against every shape the copy here had fixed first, and the live set now
runs this file's list of message forms as its own test.

The lesson is the same one, made sharper by each fix. **A control that parses a
command string is guessing.** The helper is a better guess, and it is still a
guess: it is not a shell. A message built in a variable (`git commit -m "$msg"`),
a `-F` file the same command writes first or reaches through an earlier `cd`,
or a message written by an editor is not seen here, and a commit run through
an alias is not recognized as one. The reliable version anchors on the invocation, or runs where the action actually
happens: the live set sources the same pattern list from a native `commit-msg`
hook, which reads the message git is about to record, and Layer 1 and Layer 2
sit above both.

The 2026-09-10 copy, defect included, stays in this repo's history at
`3c3cb28`, the commit `main` held when the talk started at DevOpsDays Portland,
which the `delivered/devopsdays-portland-2026` tag marks.

### Retired: `auto-reanchor.sh`

Until 2026-11-13 this mirror published `auto-reanchor.sh`, a `PostCompact`
hook that printed the re-anchor block to stderr. The live set deleted it in
llm-coding-workflow#332 because nothing it printed reached the model: a
`PostCompact` hook cannot add context, and stderr from a hook that exits 0 is
not shown to the model. The re-anchor now runs in `session-start.sh` when
`SessionStart` fires with `source: compact`, which is the only event that can
put text in context after a compaction. The mirror followed on 2026-11-13
(#49). If you installed `auto-reanchor.sh` from here, delete it and its
`PostCompact` entry; the `SessionStart` entry below already covers compaction.
The old script is in this repo's history at `89979df`.

### Fixed here first: pipes cut short under pipefail

The retired `auto-reanchor.sh` cut `git status --short` to ten lines by piping it into
`head -10` under `set -euo pipefail`. On a working tree with many changes, head
exited while git was still writing, git died of SIGPIPE, and `set -e` ended the
hook before it printed the re-anchor block. `lib/check-ai-attribution.sh` had
the same shape in `echo "$scrubbed" | grep -qiP`: sourced by a caller that sets
pipefail, a message longer than a pipe buffer with an attribution near its top
read as clean, because echo died once grep had its match. Both were changed to
capture the output and search or cut the captured text, as
`check-commit-message.sh` does for its issue-link check, and
`tests/test_hooks.py` ran them on a 20,000-file working tree and a
200,000-line message (#34).

These fixes were made here on 2026-10-31, and llm-coding-workflow#482 brought
them back into the live set at `2255e69`. That fix matters most there: the live
native `commit-msg` hook sources the library under pipefail, and a test there
showed a commit with an attribution near its top going through. The re-anchor's
capture-then-cut now lives in `session-start.sh`, here and in the live set, and
`tests/test_hooks.py` runs it on the same 20,000-file tree.

### Install

```bash
mkdir -p ~/.claude/hooks
cp -R hooks/claude-code/. ~/.claude/hooks/
chmod +x ~/.claude/hooks/*.sh
```

Copy the `lib/` directory too, which `cp -R` does. `check-commit-message.sh`
runs `lib/extract_commit_message.py` and sources `lib/check-ai-attribution.sh`
from beside itself, and without either it refuses every commit rather than skip
the check silently. Neither needs an execute bit: the helper is run with
`python3`, which must be on `PATH` along with `jq`, and the library is sourced.

Then wire them up in `~/.claude/settings.json`:

```json
{
  "hooks": {
    "SessionStart": [{"hooks": [{"type": "command", "command": "~/.claude/hooks/session-start.sh"}]}],
    "PreToolUse": [
      {"matcher": "Bash",       "hooks": [{"type": "command", "command": "~/.claude/hooks/check-commit-message.sh"}]},
      {"matcher": "Edit|Write", "hooks": [
        {"type": "command", "command": "~/.claude/hooks/block-sensitive-files.sh"},
        {"type": "command", "command": "~/.claude/hooks/enforce-prd-issue-first.sh"}
      ]}
    ],
    "PostToolUse": [
      {"matcher": "Edit|Write", "hooks": [
        {"type": "command", "command": "~/.claude/hooks/validate-file.sh"},
        {"type": "command", "command": "~/.claude/hooks/check-aboutme.sh"},
        {"type": "command", "command": "~/.claude/hooks/check-rule-frontmatter.sh"},
        {"type": "command", "command": "~/.claude/hooks/cascade-decision-check.sh"}
      ]}
    ],
    "Stop":        [{"hooks": [{"type": "command", "command": "~/.claude/hooks/auto-test-on-stop.sh"}]}]
  }
}
```

Restart the agent. `session-start.sh` fires on entry and again after every
compaction (an entry with no `matcher` runs for every `source`); the rest fire
on their events.

### Deliberately not published

Three hooks from the working set are held back, so you know they exist rather
than wondering what was cut:

- `harvest-journal.sh` (SessionEnd) writes into a personal notes vault. Capture,
  not enforcement.
- `confirm-gitlab-push.sh` (PreToolUse) is bound to a corporate GitLab host.
- `statusline.sh` is cosmetic.

Client-side git hooks are a speed bump, not a wall: `--no-verify` defeats both.
The wall is CI, in [`../workflows/`](../workflows/), because the agent cannot
pass `--no-verify` to GitHub Actions.

## 2. Git hooks → `<repo>/.git/hooks/`

Tiered enforcement, fail-fast, language-aware. Detects Python /
Node / Rust / Go by config files at the repo root and runs the
appropriate linters and tests.

| Hook | Tier | Runs | Bypass |
|---|---|---|---|
| `pre-commit` | 1 | Fast lint + type check on **staged files only** (<5s target). Docs-only commits skip lint entirely. Per-repo opt-outs: `.skip-lint`, `.skip-typecheck` | `git commit --no-verify` |
| `pre-push` (any branch) | 2 | Secret scan (AKIA, ghp_*, sk-*, BEGIN PRIVATE KEY) + unit tests. `.skip-unit-tests` opts out | `git push --no-verify` |
| `pre-push` (main only) | 3 | e2e gate: Python `tests/e2e/`, Node `test:e2e` script, or `scripts/e2e-test.sh`. `.skip-e2e` opts out. `.direct-push-allowed` skips all pre-push checks | Admin force-push on a protected branch |

### Fixed here first: the secret scan passed files it should have blocked

As synced, `pre-push` ran the content scan with `grep -EnP`. GNU grep rejects
`-E` and `-P` together ("conflicting matchers specified", exit 2), and with
stderr discarded that error read as "no match", so the scan passed every file.
The copy here uses `grep -nE` (the patterns are plain ERE, and BSD grep has no
`-P`) and is tested against a committed secret in `tests/test_hooks.py`.

A second defect sat behind the first. The scan piped grep into `head -5` under
`set -o pipefail`, so on a file with many matches `head` exited, grep died of
SIGPIPE, and the pipeline's failure again read as a clean file. The copy here
captures the matches first and truncates only the listing, with a test that
commits a file of 200,000 keys.

Both fixes were made in this mirror (2026-10-16 and 2026-10-31), after the
2026-09-10 sync. The live configuration took them in llm-coding-workflow#481
(commit `a8a8072`), testing a file for text with `grep -qI ''` rather than
piping `file` into `grep`; the copy here took that line back on 2026-11-13, so
the secret scan matches the live one line for line. The rest of the live
`pre-push` has moved on (it scopes the Python tiers to the files a push
changes, and checks PRD numbering) and is not mirrored. If you installed
`pre-push` from here before 2026-10-31, copy it again.

### Install (per repo)

```bash
cp hooks/git/pre-commit  /path/to/your-repo/.git/hooks/
cp hooks/git/pre-push    /path/to/your-repo/.git/hooks/
chmod +x /path/to/your-repo/.git/hooks/pre-{commit,push}
```

`.git/hooks/` is per-clone and not under version control. Re-install
after every `git clone`. Pair with `core.hooksPath` set to a tracked
directory if you want them versioned across the team.

## 3. GitHub Actions workflow → `<repo>/.github/workflows/`

Defense in depth for anyone who pushes without the local hooks
installed. See [`../workflows/ci.yml`](../workflows/ci.yml). Drop it
into your repo's `.github/workflows/` and adapt the test command to
your runner.

## What gets past all of this

Read [`../docs/the-framework.md`](../docs/the-framework.md) for the
full bypass column per artifact. Stacking layers is the point:
no single hook is unbypassable, but compromising the whole stack
requires multiple distinct moves at once.

## License

These scripts are MIT-licensed for free reuse (the talk repo
overall is CC BY 4.0 for prose; code artifacts are MIT). Steal
them, adapt them, ship them.
