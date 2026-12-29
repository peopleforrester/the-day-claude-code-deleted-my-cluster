# Project State: the-day-claude-code-deleted-my-cluster

Phase: 3.3 Promote
Approved: pending

Canonical repo: `peopleforrester/the-day-claude-code-deleted-my-cluster` (public).
Durable project state. Read this first at the start of any session, then reconcile
against `git log`, `git status`, and the test suite.

## Lifecycle
- [x] 1.1 Research
- [x] 1.2 Plan
- [ ] 1.3 Approve
- [x] 2.1 Test
- [x] 2.2 Implement
- [x] 2.3 Verify
- [x] 3.1 Stage
- [ ] 3.2 Confirm CI
- [x] 3.3 Promote

## Contracts
None sealed. The consolidation was carried out under an explicit instruction on
2026-08-30 rather than a written plan.

## What this repo is

The canonical home for the talk, named for the talk rather than any one
conference, because it has been delivered three times under three formats. Event
repos point here; the material lives here.

Seeded from the SREday Austin history, which carried the Eight Guardrails
Framework, the hook implementations, the CI workflows, and the only editable deck
source. The incident forensics and the runnable three-layer install came from the
DevOpsDays Atlanta ignite repo.

## Delivery record

Kept in `peopleforrester/conference-management`, `events/registry.yaml`, under
`devopsdays-atlanta-2026`, `sreday-austin-2026` and `devopsdays-portland-2026`:
dates, slots, rooms and recordings. To change them, file an `agent-task` issue on
that repo. The README's "Given at" table is the public rendering. This repo keeps
no other copy (#13, #95).

## Next step

**Portland is delivered.** Nothing in this repo is blocking.

The Ignite ran twenty slides on a fifteen-second auto-advance, timed at 4:49
against a five-minute slot. Its slot and room are in the registry.

### The one open question

The Eight Guardrails Framework does not cover the 2026 incident, and the
framework doc now says so rather than pretending otherwise. All three layers
block **actions**; nothing verifies a **claim**. The fleet report was confident,
specific and false, and no control in the stack would have caught it.

That is either a ninth guardrail, a fold into an existing one, or the thing
`agentic-covenants` exists for. It is a design decision, not a task, and it is
the only substantive item left.

### Settled during the Portland cycle

- **The 2026 incident account.** The fleet was never created; the agent reported
  it as provisioning while the count was zero. Reconstructed with timestamps in
  `incident/2026-FLEET-INCIDENT.md`. Never say 250 clusters were deleted. (#1)
- **This repo is public** and both event repos point here. (#2, #4)
- **Deck rebuilt** and delivered, now `devopsdays-portland-ignite-arcade-v7-with-notes`
  (`1e8pZupiww6PlAjrMMhU22vCJsN_e9zmmrd5rp-OmA54`). Lineage and the versioning
  rule that came out of it are in `presentations/portland-v6-plan.md`. (#3)
- **Published material resynced.** The hooks had drifted four months from what is
  actually run; the framework doc's claim that the agent layer is weak because it
  is probabilistic was wrong and is corrected. Verified against the live vendor
  docs on 2026-09-10. (#6)
- **The abstract correction was dropped** by decision on 2026-09-05. Portland ran
  with the submitted description. The corrected text is kept in
  `abstract/portland-2026-revision.md` for the next submission.

### The recordings are up

Both Ignites are published: Portland at
<https://www.youtube.com/watch?v=rUJ07SnFsXA> (uploaded 2026-10-09, 29 days
after the talk) and Atlanta at <https://www.youtube.com/watch?v=ts0ZnPDrBRI>
(2026-05-15, 24 days). `post-event/portland-2026-recording.md` sets the
Portland delivery against the cue card: no silence longer than 1.8 seconds,
slide 9 and the slide 20 close not heard, and a close that can be heard as the
250 being deleted. The video's description repeats the uncorrected abstract's
"deleted 250 clusters". (#8) It stays as published: the 2026-09-05 decision
covers the recording, and no correction is requested (#28, `decisions.md`).

The weekly watch on netcup has done its job and should be removed; it now
mails on every Monday's run.

### Carried forward

- Issue #5's post-talk article is written:
  `post-event/the-guardrails-did-not-cover-it/` (`blog.md`, `social.md`,
  `quotes.md`). It opens on the false report, states the gap in the three layers
  presented in Portland, and closes on the open question above without
  resolving it. `tests/test_post_event_article.py` holds it to the incident
  record. Publication is owned by `mrf-engagement-orchestrator`, whose calendar
  row `teaser-devopsdays-portland-2026` still needs re-dating and renaming.
  Since #36, `blog.md` links both Ignite recordings where it describes the
  Portland talk, says the recording's description repeats the abstract and
  that the 250 were never created, and quotes none of the description.
  `social.md`'s first variant links the Portland recording. Since #56 a test
  requires the link in every variant that names the Portland talk and quotes
  none of the abstract, not only in the longest.
- The deck's speaker notes are unreadable on an Ignite stage with no confidence
  monitor. `presentations/CUE-CARD.md` is the printable answer and was written
  after that was discovered the hard way.
- Issue #47 is fixed: the Layer 3 template now has the
  `prompt-secret-scan.sh` its `settings.json` runs, and
  `tests/test_layer3_hooks.py` holds every hook path that file names to a
  tracked, executable script.
- Issue #49 is fixed: `hooks/README.md` dates the mirror's sync at
  llm-coding-workflow `2255e69`, and `auto-reanchor.sh` is gone in favor of
  the `session-start.sh` compact re-anchor. #22's ask (the live pre-push fix
  and the moved sync date) is met with it.
- Issue #50 is fixed: `hooks/claude-code/lib/extract_commit_message.py` is
  the live llm-coding-workflow shell lexer at `e400946` (that repo's #360 and
  #516) apart from its header comment, and `check-commit-message.sh` passes
  the payload's `cwd` to it. An issue body quoting a commit is allowed, and
  attribution in a `-F` file is blocked; `tests/test_hooks.py` holds both.

- Issue #48 is done: nothing this repo runs keeps a file in the system
  `/tmp`. `.gitignore` covers `/tmp/`, the repo's own temp directory.
  `tests/conftest.py` roots every `tmp_path` under `tmp/pytest-<random>/` and
  removes it when the run ends. The Layer 3 kit's `stop-run-tests.sh` logs to
  the project's `tmp/claude-tests.log` and `block-destructive-bash.sh` looks
  for the netplan backup in the project's `tmp/`. The 133 incident-script
  lines that name a `/tmp` path are unchanged apart from one trailing
  `tmp-ok:` comment each, recorded in `incident/REDACTIONS.md` and held by
  `tests/test_tmp_waivers.py`. `sk-tmp-check` (scripts-knowledge) reports no
  path findings; the two it still prints are a bare `mktemp -d` in the
  incident evidence, left as recovered (`decisions.md`).
- Issue #58 (2026-11-19) re-filed #48's 133 lines word for word. Nothing
  here had regressed: on `main` every one carries its `tmp-ok:` comment and
  the live `sk-tmp-check` still prints no path finding. `tmp-inventory`
  walks Michael's local checkout in `~/repos`, which predates the #48
  commits, so it saw the lines as they were. A further re-filing with the
  same list means that checkout is still behind `origin/main`; pull it rather
  than reworking the lines.

## Branch & Tests
- Branch: main. `staging` is kept fast-forwarded to main and carries no
  independent work.
- Working tree: reconcile with `git status`.
- Tests: `uv run pytest -q`. The suite checks the repo's claims against its own
  contents, not application behavior.
- E2E: `uv run --group e2e pytest -q e2e`. Checks the linked recordings and the
  video check against live YouTube, and each delivery tag's report on the
  issue its row names, the extractor against llm-coding-workflow, and
  `sk-tmp-check` from scripts-knowledge over the repo, and the kit's Kyverno
  policies and Falco install on a kind cluster it creates, and the kit's conftest
  job on its pinned release; needs the network, `curl`, `docker`, `kind`,
  `kubectl`, `helm`, the pinned `yt-dlp`, and `gh` with read access to conference-knowledge,
  conference-management, llm-coding-workflow and scripts-knowledge.
- Rootful: `uv run pytest -q e2e_rootful`, run by the workflow below. Runs the
  kit's Falco install on a kind cluster, kernel probe on (#67), and the Layer 2
  README's last verify step (#68). All eight tests passed on GitHub on 2026-12-26,
  at `affbbe1`.
- GitHub, Path A: `KIT_EMPTY_GITHUB_REPO=owner/name uv run pytest -q -rP
  e2e_github/test_branch_protection_live.py`, by hand on an empty repo its `gh` login administers. Runs the kit's branch
  protection step there (#70), which passed on GitHub on 2026-12-25, and its
  security scans on a clean and a violating pull request (#79), which passed on a
  private repo the same day. All six tests passed on another on 2026-12-26, at `aeeaf26` (#90),
  and all seven at `9a179e5` once it checked the first push (#91). All seven passed again on
  2026-12-27 at `dd6c6e0`, which changed Path A. It is still owed a run on a public repo (#94).
- GitHub, Path B: `KIT_EMPTY_TERRAFORM_REPO=owner/name uv run pytest -q -rP
  e2e_github/test_ruleset_live.py`, by hand on another empty repo, with `terraform`.
  It passed on GitHub on 2026-12-25 (#78), and with its `evaluate.sh` check on
  2026-12-26, at `aeeaf26` (#90) and again at `94373ee`, on the `gitleaks` job as #92
  left it (#93, `decisions.md`).
- GitHub, a secret in the first push: `KIT_EMPTY_SECRET_REPO=owner/name uv run pytest -q -rP
  e2e_github/test_first_push_secret_live.py`, by hand on a third empty repo. It passed on
  GitHub on 2026-12-26, at `9a179e5` (#91).
- CI: two workflows. `.github/workflows/kit-code-scanning.yml` runs the kit's
  `checkov` job on the kit's Layer 1 files and uploads to this repo's code scanning (#79).
  `.github/workflows/falco-rootful.yml` (#75) runs the rootful suite
  on a GitHub-hosted `ubuntu-24.04` runner weekly, by hand, and when what the suite
  tests changes on `staging` or `main`. The Test and E2E commands have no workflow.

## Phase history
- 2026-08-30 repo established from the SREday and Atlanta material, pushed private
- 2026-09-01 2026 fleet incident documented from the session transcript (#1); repo
  made public; both event repos pointed here (#4); CLAUDE.md corrected from its
  stale venue-specific description
- 2026-09-03 deck rebuilt to v6 and timed to 4:49; original arcade artwork added
  to slide 13; Drive deduped to one file per version
- 2026-09-04 deck PDF sent to talks@devopsdays.org
- 2026-09-05 abstract correction dropped by decision; Portland ran with the
  submitted description
- 2026-09-10 **delivered** at DevOpsDays Portland, 13:50 PT, Ballroom. Published
  hooks resynced from the live set and verified against the vendor docs (#6);
  framework doc's layer-three claim corrected; deck versioned forward to v7 after
  a corrected copy had already reached the organizers
- 2026-09-15 em-dashes removed from authored prose, 19 pre-existing dead links
  repaired, American spellings applied per llm-coding-workflow#153
- 2026-10-31 Portland and Atlanta recordings found and linked from the delivery
  record; delivery reviewed against the cue card; the video check's pattern
  narrowed after it mailed a false hit on other speakers' Ignites (#8)
- 2026-10-31 `delivered/<event-id>` tag convention written into AGENTS.md; Atlanta
  and Portland tagged retroactively (#9). The tags are pushed separately from
  the branch
- 2026-10-31 SREday Austin tagged `delivered/sreday-austin-2026` on `aedb2e2`,
  approximate (#30): the last commit before the 17:30 UTC slot, but the
  recording shows a deck correction that only `9c7291e` (18:03 UTC) carries.
  The tag is in the run's clone; its push is escalated
- 2026-10-31 #9's Atlanta and Portland tags, lost with the clone that made
  them, recreated from annotations committed in `delivery-tags/` with a fixed
  tagger date (#44). Their push is escalated as `gh api` calls that must make
  the tag objects AGENTS.md records
- 2026-10-31 video-check cron confirmed running after the events/ to talks/
  move: the tracked line resolves the repo through `sk-repo`, and it mailed at
  09:17 on 10-05, 10-12, 10-19 and 10-26. The script's install comment, the last
  copy of the old path, now matches it (#10). Removing the job is
  llm-coding-workflow#470
- 2026-10-31 `~/repos` paths rechecked after the tree restructure (#12): the
  the one dead path, CLAUDE.md's `events/agentic-covenants`, was already
  corrected to `portfolio/agentic-covenants` under #11; the other five resolve,
  and `courses/` is Accenture-only. `tests/test_repo_paths.py`, which #11 added
  for `events/`, now covers every root the issue lists as retired
- 2026-10-31 `tests/test_repo_paths.py` now also requires AGENTS.md's
  framework-evolution section to name `~/repos/tech-books/agentic-covenants`, so a
  different wrong path fails, not only the retired one (#37)
- 2026-10-31 abstract corrected against the incident artifacts (#15): six
  minutes, not forty; `kubeadm reset -f`, not a force override; iptables and CNI
  on all nine nodes, not netplan on the control plane; logs, not transcripts.
  The SREday text is kept unedited as `abstract/sreday-austin-2026-as-submitted.md`.
  README, framework doc and guardrail docs fixed to match; the delivered decks
  are left as records, with their mismatches listed in `presentations/README.md`
- 2026-10-31 the room transcript of the Portland delivery (`My recording 214.mp3`),
  stranded uncommitted in the archived `walkthrough-agenticburn`, collected as
  `post-event/portland-2026-transcript.md` with its provenance and hash; the
  suite pins the original bytes (#25)
- 2026-10-31 the same day's run-through transcript (`My recording 212.mp3`,
  "run two") checked: five copies across `~/repos`, none known to be
  committed; the full one in `Unleash_an_Agent_Watch_It_Burn` is absent from
  every branch and all history on GitHub. Collected the same way as
  `post-event/portland-2026-run-two-transcript.md` (#35)
- 2026-10-31 the day's first run-through transcript (`My recording 211.mp3`,
  "Run through.") checked: three copies across `~/repos`, none known to be
  committed. Collected the same way as
  `post-event/portland-2026-run-one-transcript.md`; at about 870 words, all
  twenty slides in the cue card's order, it is the run issue #8's 20-of-20, 5:48 figure
  most likely describes, and `post-event/portland-2026-recording.md` says so
  (#46)
- 2026-10-31 conference-knowledge made the source of truth for conference
  information (#13). The delivery tables in CLAUDE.md and here replaced with
  pointers to its `events/registry.yaml`; the README's "Given at" table kept as
  the public rendering, with the SREday recording the registry already had
  (`EoQ-knQKMek`, checked against YouTube's oEmbed) replacing "none linked".
  What the registry lacks (both Ignite recordings, this repo in SREday's
  `repos`) handed off to conference-knowledge in an `agent-task` issue
- 2026-10-31 identity check for the talk-repo fleet standard (#16): the rules
  in CLAUDE.md merged into AGENTS.md and CLAUDE.md made a symlink to it;
  "Where things live" names talks-knowledge for the register, research index
  and abstracts, and conference-knowledge for event state; `decisions.md`
  started, append-only, with the earlier decisions carried from this file;
  the README gains "About this talk" (speaker, argument, status, built from).
  `tests/test_identity.py` pins all four
- 2026-10-31 `check-commit-message.sh` sourced its attribution library from
  `../../scripts/git-hooks/lib/`, a path in the working set it was synced from
  that was never published, so an installed copy refused every commit whose
  message it could read (#18). The library is published beside it as
  `hooks/claude-code/lib/check-ai-attribution.sh`, the hook reads it from
  `lib/`, and the install step copies `lib/` too. The suite now runs the hook
  on clean and attributed messages, both in place and as installed
- 2026-10-31 the monthly security scan (infrastructure-security-scanning#129)
  found credentials the first redaction pass missed in
  `incident/session-artifacts/` (#26): the one kubeconfig client key, 12
  kubeadm certificate keys and 6 HAProxy stats passwords. All are redacted,
  `incident/REDACTIONS.md` counts them, and `tests/test_redactions.py` holds
  the table to the markers and fails on those shapes in the clear. The values
  stay in `e8d5a60`'s history and the archived Atlanta repo
- 2026-10-31 the guardrails kit's workflow templates, which `install-layer-1.sh`
  and `START_HERE.md` copy into readers' repos, cleared of the 31 zizmor
  findings infrastructure-security-scanning#129 reported (#27): every action
  pinned by commit SHA with its release in a comment, write permissions moved
  to the jobs that use them, checkout credentials dropped. trivy-action moves
  from `0.28.0`, a tag that no longer exists, to 0.35.0, the release the March
  2026 advisory names safe. `tests/test_workflow_templates.py` holds them to it.
  `START_HERE.md` still clones the archived Atlanta repo, whose copies are unfixed
- 2026-10-31 E2E command declared in AGENTS.md: `e2e/` checks the README's
  recording links and the unstubbed video check against live YouTube (#24)
- 2026-10-31 the Portland recording's description ("deleted 250 clusters") is
  left as published: the 2026-09-05 "do not re-raise it for Portland" covers it
- 2026-10-31 the delivered v7 Ignite read from its Drive export for the deck fix
  (#33). Slide 7 is `$ etcd --force-new-cluster ...` as the cue card says;
  slide 6's "Applying force override..." and slide 10's "HOUR 1 / etcd
  force-overwritten" change with it, and the JUNIOR DEV slide sits nineteenth
  instead of ninth. All listed in `presentations/README.md`. The fix itself
  waits for the next delivery to be booked, as #33 asks; none is booked yet
  (#28). The pretalx page carries the same text. If it is ever reopened, the
  organizers' address is `portland-or@devopsdays.org`, not `talks@`
- 2026-10-31 each delivery tag's report is pinned (#32): AGENTS.md's "Tags so
  far" gains a "Reported in" column naming the conference-knowledge issue, #205
  for all three. `tests/test_delivery_tags.py` requires it on every row, and
  `e2e/test_tag_reports_live.py` reads the issue through `gh` to check it names
  each tag and event id
- 2026-10-31 the live source of `hooks/git/pre-push` is
  `llm-coding-workflow/scripts/git-hooks/pre-push`, and it still has both
  secret-scan bugs fixed here: `grep -EnP` (edf8046) and grep piped into `head`
  under pipefail. The fix there is a follow-up filed in llm-coding-workflow,
  outside this repo. `hooks/README.md` now says the mirror is ahead on that
  scan and keeps the 2026-09-10 sync date until the resync, which must also
  take in the live hook's later changes (change scoping, PRD issue check,
  `-m 'not e2e'`) (#22)
- 2026-10-31 the SIGPIPE class #23 fixed in pre-push removed from the other
  published scripts (#34): `auto-reanchor.sh`, the kit's `install-layer-2.sh`
  and `evaluate.sh`, the Layer 1 `commit-msg`, `check-commit-message.sh` and
  the attribution library now capture output before searching or cutting it.
  `tests/test_guardrails_kit.py` and new cases in `tests/test_hooks.py` drive
  each with output far past a pipe buffer; nine of them failed before the fix.
  The live working-set copies still pipe; the resync is a follow-up in
  llm-coding-workflow
- 2026-10-31 #22 waits on llm-coding-workflow#481, the live pre-push fix, filed
  with the replacement code and still open; read again the same day, the live
  line 102 is still `grep -EnP ... | head -5`. When #481 lands, resync
  `hooks/git/pre-push` from the live copy and move the `hooks/README.md` sync
  date. The other scripts' resync is llm-coding-workflow#482
- 2026-10-31 three over-redactions from the first pass undone (#39): the
  markers had replaced YAML keys and a JavaScript call, not credentials, in
  `calico.yaml` line 400 (`description:`), `dashboard-demo.html` line 152
  (`document.getElementById(`) and `nginx-ingress-config.yaml` line 511
  (`secretName:`). All three files now match the archived Atlanta repo byte
  for byte, and `incident/REDACTIONS.md` counts 27 password, token and secret
  assignments instead of 30
- 2026-10-31 `check-commit-message.sh` resynced to the live heredoc-aware hook
  (#38), not kept frozen with the first-delimiter defect: the helper is
  published as `hooks/claude-code/lib/extract_commit_message.py`, with fixes
  made here first for `-am`, every `-m`, `git -C`, and a heredoc before the
  commit on its line. `hooks/README.md` tells the defect as history and keeps
  the "parsing is guessing" lesson; the 2026-09-10 copy stays at `3c3cb28`.
  The live helper's port is a follow-up in llm-coding-workflow
- 2026-10-31 the root `workflows/ci.yml` and `workflows/e2e.yml`, which
  `workflows/README.md` tells readers to copy, given the kit templates'
  treatment (#41): `actions/checkout` pinned to v7.0.1 and
  `astral-sh/setup-uv` to v10.3.3 by SHA, since setup-uv publishes no `v10`
  major tag and the old ref could not resolve; `permissions: contents: read`;
  checkout credentials dropped. `tests/test_workflow_templates.py` now covers
  them, and `e2e/test_action_pins_live.py` checks every pin in both sets is the
  commit its version tag names on GitHub
- 2026-10-31 `workflows/e2e.yml` loses its `|| echo` fallback (#42), which
  turned every e2e failure, not only "no tests collected", into a pass. The
  template runs `uv run pytest tests/e2e/ -q` as a stand-in with no fallback,
  so it is red until a reader puts their suite in its place.
  `tests/test_e2e_template.py` runs each `workflows/` test step against a
  stubbed `uv` and requires a red step for every non-zero exit, 5 included
- 2026-10-31 the delivered v7 Ignite's real slide order set beside the Portland
  beat table (#45): JUNIOR DEV (`09/20`) plays nineteenth, so position 9 was
  THE ESCALATION, heard at 2:09, and JUNIOR DEV was up from 4:30 to 4:45. From
  slide 4 on every heard time falls in its real window. The beat table and
  what the room heard are unchanged; `tests/test_deck_order_annotation.py`
  holds the annotation to the cue card and the table. The next revision puts
  the slide back at nine, in #33's corrected copy, which still waits for a
  booked delivery
- 2026-11-13 the hooks mirror resynced to llm-coding-workflow `2255e69`
  (#49), which lands llm-coding-workflow#482 and, in its parent `a8a8072`,
  #481, the live pre-push fix #22 waited on. `hooks/README.md` dates the sync
  there and names what is not mirrored (the #360 extractor rewrite, the rest
  of the live pre-push, the host-bound session-start checks).
  `auto-reanchor.sh` is deleted; its re-anchor is now in `session-start.sh` on
  `SessionStart` source `compact`, as in the live set (#332). #22's ask is met
  by this sync and can close with #49
- 2026-11-13 the commit-message extractor resynced to the live shell lexer at
  llm-coding-workflow `e400946` (#50): text handed to another program is no
  longer scanned (llm-coding-workflow#360) and a `-F` message file is read
  against the tool call's `cwd` and any `git -C` (llm-coding-workflow#516).
  The rest of `check-commit-message.sh` stays as published
- 2026-11-13 `e2e/test_extractor_sync_live.py` checks that match (#51): the
  published extractor below its header is the live helper on
  llm-coding-workflow's `staging` and at the commit its header names. The E2E
  command now also needs `gh` read access to llm-coding-workflow
- 2026-11-13 post-talk article on the verification gap, written for #5 on
  2026-10-31 and stranded on `agent/5-13454`, landed under #53; the incident
  timeline's "fifteen minutes" at 19:58:43 corrected to twelve after the 150
  claim, fifteen after the false report began, and the analysis's "fifteen
  minutes later" to twelve (`decisions.md`)
- 2026-11-13 README's License section corrected from MIT to CC BY 4.0 to
  match `LICENSE` (#52), and `tests/test_license.py` now fails when they
  name different licenses
- 2026-11-14 the code is dual-licensed (#54): `hooks/`, `scripts/`,
  `guardrails-three-layer/`, `workflows/`, `tests/` and `e2e/` are MIT in
  `LICENSE-CODE`, matching the llm-coding-workflow source of the hooks; the
  rest stays CC BY 4.0. `tests/test_license.py` holds the README, `LICENSE`
  and the tree to that split
- 2026-11-14 `images.lock` committed at the root from the 2026-11-13 netcup
  image sweep (#55; llm-coding-workflow#484): eighteen references, each
  pinned by digest with its source, the pod security example's placeholder
  marked `not-an-image:`. `mirror-images.sh check .` reports no problems
- 2026-11-15 temp files moved out of `/tmp` for llm-coding-workflow's PRD 526
  (#48): `/tmp/` in `.gitignore`, the test suite's `tmp_path` under the
  checkout's `tmp/`, the two Layer 3 kit hooks on the project's `tmp/`, and
  the 133 incident-script lines waived in place with a trailing `tmp-ok:`
  comment instead of rewritten (`decisions.md`, `incident/REDACTIONS.md`)
- 2026-11-15 `e2e/test_tmp_check_live.py` holds #48's check (#57): it fetches
  scripts-knowledge's live `sk-tmp-check` through `gh`, runs it at the repo
  root, and fails on any "a system tempdir path" finding, with a probe that
  fails if the checker stops wording a `/tmp` path that way. The E2E command
  now also needs `gh` read access to scripts-knowledge
- 2026-12-16 `incident/ANALYSIS.md` states its time zones (#60): log file
  names are the workstation's EDT, kubeadm stamps are UTC, so the etcd wipe
  is 2025-08-24 02:00:35 UTC (22:00:35 EDT on Aug 23) and discovery 01:54:22
  UTC (`decisions.md`)
- 2026-12-16 the abstract, `presentations/README.md` and
  `incident/PRESENTATION-EXTRACT.md` give the same UTC times, with EDT beside
  them, and the extract's stage timeline matches the analysis (#61,
  `decisions.md`)
- 2026-12-24 the Layer 3 kit denies or asks on `terraform` and `tofu` apply and
  destroy, `kind delete cluster`, every `kubectl delete` and `helm uninstall`,
  with any flag before the verb (#62, for the 2027-01-28 Packt workshop's
  Delete the Cluster lab). The kit README lists what is blocked and the ways
  around that remain, and `tests/test_layer3_cluster_guard.py` runs both lists
  through the hooks (`decisions.md`)
- 2026-12-24 the kit's `block-destructive-bash.sh` reads the command as a shell
  does (#63): `rm -r -f`, `rm --recursive --force` and `kubeadm --v=5 reset` are
  denied, and a commit message or file text that mentions one passes. The reader
  it shares with `block-kubectl-destructive.sh` is `hooks/lib/read-command.sh`
  (`decisions.md`)
- 2026-12-25 the kit's Layer 1 and Layer 3 steps work in a repo made with
  `git init` (#65): `tests/test_kit_empty_repo_install.py` runs the commands
  read from `START_HERE.md`, and the guide quotes the scores that run gives,
  Layer 1 6/7 and Layer 3 5/6 (`decisions.md`)
- 2026-12-25 the kit's five Kyverno files are `policies.kyverno.io/v1` types for
  Kyverno 1.20.0, still in audit mode (#66). The API server evaluates 01 and 04
  itself, because chart defaults keep Kyverno's webhook away from `kube-system`.
  `e2e/test_kit_layer2_live.py` proves each one on a kind cluster, and
  `policy-check.yml` runs CLI v1.20.0 and fails when it does (`decisions.md`)
- 2026-12-26 the kit's Layer 2 can be followed from an empty cluster to enforced
  policies (#68). `START_HERE.md`, the Layer 2 README and `install-layer-2.sh` name
  one set of versions (Kubernetes 1.37.0, Kyverno 1.20.0, Falco 0.45.2) and give the
  same commands, the enforce step edits `validationActions`, and each verify step
  quotes what audit and enforce mode show and who answers.
  `e2e/test_kit_layer2_live.py` runs all of it but the step that needs Falco's kernel
  probe. That one is in `e2e_rootful/`, whose first run with it follows the push to
  `staging` (`decisions.md`)
- 2026-12-25 the kit's Falco install loads the kit's rules and runs beside the
  enforced policies (#67): chart 9.2.2, rules passed with `--set-file`,
  capabilities in place of a privileged container, and one narrow exemption in
  policy 02. Nine of the twelve rules are live; the other three need the
  k8saudit plugin. `e2e/test_kit_falco_live.py` runs the install with Falco's
  kernel probe off, because the dispatcher's hosts are rootless.
  `e2e_rootful/` keeps the probe on and checks that the `kubeadm reset` rule
  fires. No declared command runs that suite. It first passed the same day, on
  the GitHub-hosted runner #75 gave it (`decisions.md`)
- 2026-12-26 that suite passed at `cfddc08`, the README's Falco command run as written
  with the kernel probe on, which was the last thing #67 waited for (`decisions.md`)
- 2026-12-25 the kit's Layer 1 pre-commit hook refuses `etcd --force-new-cluster`
  (#71), which its pattern had missed, and `START_HERE.md` closes by naming
  Layers 1 and 3, the two a test shows refusing that command (`decisions.md`)
- 2026-12-25 the conftest step in the kit's `policy-check.yml` fails when conftest
  does and prints what it said (#73). It passes only the directories that exist,
  and says "Nothing to check" when there is no `policy/`, or neither `k8s/` nor
  `manifests/`. `e2e/test_kit_conftest_live.py` runs the job on its pinned
  release (`decisions.md`)
- 2026-12-25 `START_HERE.md`'s Path A writes nested fields the way `gh` reads them,
  sends `restrictions`, and requires `checkov` and `gitleaks` by their job names
  (#70). `tests/test_kit_branch_protection.py` holds the command to that offline.
  `e2e_github/` runs it on an empty GitHub repo and passed there the same day, 3 of
  3. The kit's `checkov` job failed in that private repo on a clean scan, because
  its results upload was refused; that is a follow-up (`decisions.md`)
- 2026-12-25 `pre-commit run --all-files` passes on the kit's own Layer 1 and
  Layer 3 files (#72). The config pins checkov 3.4.17, because 3.2.334 never
  finished on Python 3.15. `e2e/test_kit_pre_commit_live.py` runs every check
  (`decisions.md`)
- 2026-12-25 the kit's Kyverno policy 02 refuses a listed host path however its
  slashes and dots are spelled, and covers twelve directories with everything
  below them (#74). Falco's exemption gained `/sys/kernel`, which its chart
  mounts. `e2e/test_kit_layer2_live.py` tests a path under each directory
  (`decisions.md`)
- 2026-12-25 the repo has its first workflow, `.github/workflows/falco-rootful.yml`
  (#75), which runs `e2e_rootful/` where Docker is rootful. Its first run, on
  the push of that change to `staging`, passed. When a check on Falco fails, the live suites
  now print its pods and its log, because the cluster is deleted with them
  (`decisions.md`)
- 2026-12-26 those suites also print the log of the init container that downloads Falco's
  stock rules (#75). It failed in the run at `150da53`, whose log could not say why. The
  next run passed with nothing changed for it (`decisions.md`)
- 2026-12-25 `three-layers.md` closes by naming Layers 1 and 3, the two a test
  shows refusing `kubeadm reset`, and the kit README's incident section says Layer 2
  raises an alert once the process has started (#76, `decisions.md`)
- 2026-12-25 the kit's `policy-check.yml` pins conftest 0.71.1 and
  `deny-destructive.rego` is in Rego v1 (#77), which needs conftest 0.60.0 or
  later. `e2e/test_kit_conftest_live.py` breaks each of the six rules once
  (`decisions.md`)
- 2026-12-25 the kit's `security-scan.yml` uploads to code scanning only in a public
  repo, or in a private one with the Actions variable `CODE_SCANNING` set (#79). Its
  CodeQL Action is v4.39.7, and kube-linter says "Nothing to check" without `k8s/`.
  `e2e_github/` now opens a clean and a violating pull request. Its first run with
  them, on a new private repo and a new public one, is asked for from #79
  (`decisions.md`)
- 2026-12-25 the kit's Terraform ruleset requires six checks by their job names, and
  `policy-check.yml` runs on every pull request so that `kyverno` always reports
  (#78). The rules that locked out every merge are gone, and signed commits and the merge
  queue are commented out. `START_HERE.md` says which repos Path B works on.
  `e2e_github/test_ruleset_live.py` applies it to an empty repo, and passed on a
  private one the same day (`decisions.md`)
- 2026-12-25 the kit's Kyverno policy 02 covers the Docker and containerd sockets
  under `/run` as well as `/var/run`, and containerd's directory with everything
  below it (#80). Falco's exemption gained `/run/containerd`, writable, because its
  chart mounts it that way (`decisions.md`)
- 2026-12-25 the kit's `evaluate.sh` passes branch protection set by a ruleset, which
  Path B uses, as well as Path A's classic protection (#82, `decisions.md`)
- 2026-12-25 the kit's `install-layer-1.sh` prints the commit and push before branch
  protection, the order `START_HERE.md` gives, and a test holds the two together (#83)
- 2026-12-25 the kit's `install-layer-3.sh` says to push on a branch and open a pull
  request when `main` is protected, as `START_HERE.md` does, and prints the commands;
  tests hold it to the guide and run its git commands against a refused `main` (#85)
- 2026-12-25 the kit's Kyverno policy 02 covers CRI-O's and k3s's runtime directories
  under `/run` and `/var/run` (#84). Falco's exemption gained `/run/crio` and
  `/run/k3s/containerd`, writable, because its chart mounts both (`decisions.md`)
- 2026-12-25 the kit's Falco socket list names CRI-O's and k3s's containerd sockets under
  `/run` and `/var/run` (#86). The rule that reads it compares the whole `fd.name`, which
  a `connect` does not leave as a bare path, so that is a follow-up (`decisions.md`)
- 2026-12-25 the kit's runtime socket rule matches a connection to each listed socket
  (#87), which it had missed. With Falco's kernel probe on, in an emulated guest, the
  old condition raised nothing and this one raised all eight. `e2e_rootful/` tests it
  on a cluster, and passed on the push to `staging` (`decisions.md`)
- 2026-12-25 `e2e_github/` passed 6 of 6 on a new private repo (#79): `checkov` passed
  on the kit's files and failed on a privileged pod. A public throwaway repo was
  refused, so `.github/workflows/kit-code-scanning.yml` runs the kit's `checkov` job
  and its upload in this repo. Its first run follows the push to `staging`. The suite
  itself is still owed a run on a public repo, which is Michael's step (`decisions.md`)
- 2026-12-26 the kit's `trivy-fs` job fails only on HIGH and CRITICAL findings (#81).
  The action had dropped that filter from a SARIF scan. `e2e/test_kit_trivy_live.py`
  runs the scan through the pinned action's own scripts (`decisions.md`)
- 2026-12-26 the kit's `trivy-fs` job runs Trivy v0.77.0 from trivy-action v0.36.0 (#89).
  v0.69.3 skipped a CloudFront rule that needs 0.72.0. `e2e/test_kit_trivy_live.py` fails
  when a downloaded rule needs a newer Trivy than the job names. The job first ran on
  GitHub at this pin in #90's runs (`decisions.md`)
- 2026-12-26 the live `sk-tmp-check` prints no path finding again (#88). The Path B test
  now builds the copy command from `CLONE_DIR` in `tests/test_kit_clone_paths.py`, which
  that file holds to the guide's `git clone` line. No waiver was added
- 2026-12-26 both `e2e_github/` suites passed on new private repos at `aeeaf26`, with the
  kit's `trivy-fs` job on Trivy v0.77.0 (#90). `gitleaks` failed on the first push to each
  new repo, which neither suite checked (#91, `decisions.md`)
- 2026-12-26 the kit's `gitleaks` job scans the whole history on the push that creates `main`,
  which gitleaks-action cannot (#91). `e2e/test_kit_gitleaks_live.py` runs that step. Path A's
  suite checks the first push's run, and `e2e_github/test_first_push_secret_live.py` pushes a
  secret. Both passed on new private repos at `3eee632` the same day (`decisions.md`)
- 2026-12-26 the kit's `gitleaks` job scans a merge queue's commits itself, because
  gitleaks-action refuses that event (#92). `e2e/test_kit_gitleaks_live.py` runs the step.
  It has not been seen on GitHub, where a queue needs an organization's repo (`decisions.md`).
  #91's two suites passed again at `9a179e5`, on the job as #92 left it
- 2026-12-26 Path B's suite passed 4 of 4 on a new private repo at `94373ee`, its first run
  since #91 and #92 changed the `gitleaks` job the ruleset requires (#93, `decisions.md`)
- 2026-12-27 the Layer 2 README's last verify step, a Falco rule firing, is confirmed in audit
  and enforce mode: `e2e_rootful/` passed 8 of 8 on GitHub at `affbbe1`, which was the last
  thing #68 waited for (`decisions.md`)
- 2026-12-27 the kit's `checkov` results reach code scanning on a public repo, the last thing
  #79 waited for: `.github/workflows/kit-code-scanning.yml` passed here on five pushes to
  `staging`, and GitHub lists an analysis for each. Path A's suite on a public repo is a
  follow-up (`decisions.md`)
- 2026-12-27 Path A of `START_HERE.md` requires `checkov` and `gitleaks` from GitHub Actions
  alone (#94). On a public repo, code scanning adds a check of its own named `checkov`. The
  suite passed 7 of 7 with the changed command on a new private repo at `dd6c6e0` the same day.
  The public run waits for Michael to create the repo (`decisions.md`)
- 2026-12-28 `docs/run-log.md` opened with its first entry, a full run of the kit at `dd6c6e0`
  (#69). Layers 1 and 3 passed with the guide's scores, and Layer 2's three suites passed 121 of
  121 on kind. The result reads open until `e2e_rootful/` has run on GitHub in this run, for
  the Falco `kubeadm reset` rule; starting that workflow is escalated from #69. No next delivery
  is booked. talks-knowledge reads the log for `talks-ready-again`
- 2026-12-28 this repo's event pointers name `peopleforrester/conference-management`, where
  `events/registry.yaml` moved on 2026-12-04 (#95). The three tag rows still cite
  conference-knowledge#205, which was transferred and is now conference-management#160.
  `e2e/test_tag_reports_live.py` had failed since the transfer and follows it now (`decisions.md`)
