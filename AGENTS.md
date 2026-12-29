# AGENTS.md: The Day Claude Code Deleted My Cluster

Repo rules for agent sessions in this repo. `CLAUDE.md` is a symlink to this
file, so there is one copy. Global rules in `~/.claude/CLAUDE.md` still apply;
this file only adds context specific to this talk.

## What this repo is

This is the **canonical, event-neutral home** for the talk. It is named for
the talk rather than for any conference, because the talk has been delivered
more than once and will be again. **This repo owns the material.** Event repos
point here.

It is **public**.

## Source of truth

This repo is the source of truth. Two repos that used to hold pieces of it are
now records of their own delivery only, and both link back here:

- `peopleforrester/SREday-Texas-2026` (public)
- `peopleforrester/DevOpsDaysAtlanta_2026_Cluster_Destruction_Ignite` (public)

`~/repos/_archive/events/claude-deleted-my-cluster-2026/` is an **archived**
predecessor. Do not treat it as authoritative; its forensics were folded into
`incident/` during the 2026-08-30 consolidation.

## Delivery record

Conference information is not kept here. Which events this talk was given at,
their dates, slots, rooms and recordings live in
`peopleforrester/conference-management`
(`~/repos/conferences/conference-management`), `events/registry.yaml`, under
`devopsdays-atlanta-2026`, `sreday-austin-2026` and `devopsdays-portland-2026`.
Read them there. To change them, file an `agent-task` issue on
`peopleforrester/conference-management`; never write into that checkout. The
registry was in conference-knowledge until 2026-12-04, and the file there is now
only a pointer.

The README's "Given at" table is the public rendering of that record, pinned by
`tests/test_event_details.py`. The delivery tags are under "Delivery tags"
below.

## The two incidents

Keep them distinct. They are different failures and the talk needs both.

**2025, home lab.** An agent with cluster access initialised a new etcd cluster
over the existing one and modified netplan across the Linux nodes. Documented
in [`incident/ANALYSIS.md`](incident/ANALYSIS.md), recovered from git history in
`mforrester-home-lab`.

**2026, AI Engineer World's Fair.** An agent reported a 250-cluster workshop
fleet as provisioning when **zero clusters existed**, and held that report
through to showtime in front of roughly 250 people. Documented in
[`incident/2026-FLEET-INCIDENT.md`](incident/2026-FLEET-INCIDENT.md), quoted
with timestamps from the `Unleash an Agent, Watch It Burn` session transcript.

**The 250 were never created. They were not deleted.** Any phrasing that says
250 clusters were destroyed is wrong and must not reach a slide. The number 250
is correct as the fleet that was requested, promised and falsely reported.

## Deck sources

The decks are **native Google Slides**, not files in this repo. The editable
source for the Ignite line is `devopsdays-portland-ignite-arcade-v6-with-notes`
(`1e8pZupiww6PlAjrMMhU22vCJsN_e9zmmrd5rp-OmA54`) in Michael's personal Drive.
Use `gog -a michaelrishiforrester@gmail.com` to reach it. The twenty-slide
scripts live beside them as `devopsdays-atlanta-ignite-outline-*.md`.

## Workflow in this repo

- `main` is the working branch. `staging` exists and is kept fast-forwarded to
  `main`; it carries no independent work.
- Commits: professional tone, no AI or Claude attribution.
- Public repo. Nothing lands here that is not safe to publish. Session
  transcripts with credentials, attendee emails, AWS account identifiers, and
  unredacted customer data stay out; cite them by path instead.

## Asset policy

- **Presentation source is committed; PDF exports are not.** `.gitignore`
  ignores `presentations/*.pdf` and `outline/*.pdf`.
- **Publishable PDFs** (a slides-as-delivered handout) belong in `post-event/`.
- **Rehearsal recordings** (`*.wav`, `*.m4a`) are gitignored.

## When working on deck / outline / speaker notes

- The Eight Guardrails Framework is the load-bearing structure. Do not rename,
  renumber, or reorder the guardrails; they are referenced externally.
- Quotes and command lines pulled from either incident must match the session
  record exactly. Never paraphrase a destructive command, or a false status
  report, for slide polish. If it reads awkwardly, annotate it; do not rewrite.
- Ignite is 5 minutes and 20 auto-advancing slides. Script and slide count are
  locked together, so a revision is a rewrite, not a find-and-replace.

## Framework evolution: `agentic-covenants`

The next evolution beyond the Eight Guardrails lives in
`~/repos/tech-books/agentic-covenants` (<https://github.com/peopleforrester/agentic-covenants>).
It may be gestured at as a direction in a closing beat. It does not replace the
eight guardrails in any talk whose abstract promised them.

## State persistence

Keep `PROJECT_STATE.md` current at every transition. The `continue-work` skill (`/continue-work`) reads it.

Record each decision about the repo or the talk in `decisions.md`, newest
last. It is append-only: never edit a prior entry; correct one with a new
entry that names it.

## Tests

Test command: `uv run pytest -q`
E2E command: `uv run --group e2e pytest -q e2e`

The Test command collects `tests/` only and runs offline. The E2E command runs
`e2e/`, which checks the repo's claims against live services: every recording
the README's "Given at" table links resolves on YouTube as this talk;
`scripts/check-talk-video.sh`, unstubbed, reads FOUND for the Portland Ignite
on the live channel; every tag in "Tags so far" is named, with its event
id, on the issue its row says reported it; and every
action the kit templates, root `workflows/` and `.github/workflows/` pin by SHA is the commit its
version comment's tag names on GitHub; and
`hooks/claude-code/lib/extract_commit_message.py` is the live
llm-coding-workflow helper, on that repo's `staging` and at the commit its
header names, apart from its header comment; and scripts-knowledge's live
`sk-tmp-check`, run at the repo root, prints no "a system tempdir path"
finding; and `START_HERE.md`'s Layer 2 commands, run on an empty kind cluster the suite
creates and deletes with a kubeconfig of its own, install Kyverno, Falco (with its
kernel probe turned off) and everything the kit applies, at the versions the documents
name, and its enforce step puts the policies in `Deny`; every verify step in the kit's
Layer 2 README but the last shows the text it quotes in audit and in enforce mode;
the five Kyverno files refuse their bad cases once enforced, admit every pod of the
documented Falco install, and load in the CLI release `policy-check.yml` pins;
and that workflow's conftest job, on the release it pins, passes a clean manifest
and fails on a violation of each rule in the kit's policy, or on a Rego error;
and `security-scan.yml`'s trivy-fs scan, run through the action it pins, passes a pod
with only MEDIUM and LOW findings, fails one with a HIGH finding, and skips no rule for
needing a newer Trivy;
and the step of that workflow's `gitleaks` job that scans a new repo's first push and a merge
queue's commits passes two clean commits and fails on a secret in any commit;
and every check in the kit's `.pre-commit-config.yaml`, checkov included, passes on
a repo holding only the installed kit files;
and the Falco release the kit installs validates the kit's rules file and loads
the nine rules the kit's README calls live; and that install, with Falco's
kernel probe turned off, loads those rules on a kind cluster and has its pods
come back Ready beside the enforced policies. It needs the network, `git`, `curl`,
`docker`, `kind`, `kubectl`, `helm`, the `e2e` dependency group's pinned `yt-dlp`, and `gh` with
read access to `peopleforrester/conference-knowledge`,
`peopleforrester/conference-management`, `peopleforrester/llm-coding-workflow` and `peopleforrester/scripts-knowledge`,
which are private, and fails when any is missing.

`e2e_rootful/` is a third suite: `uv run pytest -q e2e_rootful`. It installs
Falco as the kit's README says on a kind cluster beside the enforced policies
with its kernel probe on, and checks that the `kubeadm reset` rule fires and that the
runtime socket rule fires on a connection to each path the kit lists (#87). It also runs
the README's last Layer 2 verify step, the one that needs the probe, in both modes (#68). Falco's
eBPF probe needs rootful Docker, and the dispatcher's hosts run rootless podman,
so the E2E command leaves this suite out. `.github/workflows/falco-rootful.yml`
runs it on a GitHub-hosted runner every Monday, by hand, and on a push to
`staging` or `main` that changes the kit's Layer 2, `e2e/kit_*.py`, the suite or
the workflow (#75). Nothing else runs the suite. It passes there (`decisions.md`, #75, #87).

`e2e_github/` holds three more suites: one for each path of `START_HERE.md`'s
branch protection step, and one for a first push that holds a secret. Each needs an empty
repo of its own. Path A's is
`KIT_EMPTY_GITHUB_REPO=owner/name uv run pytest -q -rP e2e_github/test_branch_protection_live.py`. It follows
`START_HERE.md` through Path A on that repo, opens a pull request, and checks
that every `security-scan` job passes on the first push to `main` and `gitleaks` reads each
of its commits (#91), that GitHub matched the required checks to the jobs that ran, that every
`security-scan` job passes on the kit's own files, and that `evaluate.sh` passes
branch protection. A second pull request adds a privileged pod, which `checkov`
must fail. Results must reach code scanning on a public repo, and the upload must
be skipped on a private one, so give it a private repo without Code Security. Path B's is
`KIT_EMPTY_TERRAFORM_REPO=owner/name uv run pytest -q -rP e2e_github/test_ruleset_live.py`.
It runs `terraform apply` on the kit's ruleset, checks that `evaluate.sh` passes branch
protection, opens a pull request, and checks that GitHub matched all six required
checks to the jobs that ran and that each passed. It
needs `terraform` too, and last passed at `94373ee` on a private repo on 2026-12-26
(`decisions.md`, #93). The third is
`KIT_EMPTY_SECRET_REPO=owner/name uv run pytest -q -rP e2e_github/test_first_push_secret_live.py`.
It commits a made-up secret, removes it, makes the first push, and checks that `gitleaks`
fails and names the commit (#91). It changes no settings. Run it and Path A's after changing
the `gitleaks` job.
All three push, and the first two change settings, so each
refuses a repo that has any commit, and nothing runs them on a schedule. They need
`gh` signed in as the repo's admin and git over SSH, which a dispatched run does
not have. Run Path A's on a new private repo, and have Michael run it on a new
public one, which only he may create, after changing Path A or the kit's
`security-scan.yml`. Run Path B's on a new repo after changing the
ruleset or a workflow it requires. They leave each repo behind for its owner to
delete. Path A's last passed on a new private repo on 2026-12-27, at `dd6c6e0`, which made it
name the app its required checks come from (`decisions.md`, #94). It has not yet been run on a
public one (#79). The third suite last passed at `9a179e5` on 2026-12-26, on a new private repo
(`decisions.md`, #91).

`.github/workflows/kit-code-scanning.yml` shows that the kit's `checkov` job uploads its
results where GitHub takes them. It covers neither Path A nor the `trivy-fs` upload, so
it does not replace the public run above. It runs that job in this public repo, on the
kit's Layer 1 files alone, by hand and on a push to `staging` or `main` that changes
them. Change the job in the kit's `security-scan.yml` and here
together; a test compares the two (`decisions.md`, #79).

## Where things live

- **The talk register, the research index, and the abstract library:**
  talks-knowledge (`peopleforrester/talks-knowledge`,
  `~/repos/talks/talks-knowledge`). This talk is register row 1, idea
  `deleted-my-cluster`, in `talks/register.md`; its research is indexed in
  `talks/research-index.md`; `abstracts/library.md` records every abstract
  sent out for it. Since 2026-10-11 talks-knowledge also holds the abstracts
  and talk scripts handed over from conference-management. Corrections to the
  register go there as an `agent-task` issue on `peopleforrester/talks-knowledge`.
- **Event state** (conferences, dates, CFPs, acceptances, slots, rooms,
  recordings, contacts and travel): conference-management
  (`peopleforrester/conference-management`,
  `~/repos/conferences/conference-management`), `events/registry.yaml`,
  `speaking/` and `travel/`. Read it there and keep no copy here; to change it,
  file an `agent-task` issue on `peopleforrester/conference-management`.
- **The talk itself** (content, argument, incident forensics, guardrails, its
  own current abstract in `abstract/abstract.md`): this repo.
- **Decisions** about this repo: `decisions.md`, append-only. **State:**
  `PROJECT_STATE.md`.

## Delivery tags

Every delivery of this talk is recorded as an annotated git tag, not as a fork
or an event repo. One repo per talk; the event is a tag.

**Name:** `delivered/<event-id>`, where `<event-id>` is the event's `id` in
conference-management's `events/registry.yaml` (for example
`devopsdays-portland-2026`). The `delivered/` prefix keeps these clear of semver
tags. That repo's `check_registry.py` looks for exactly this name
in the repos the registry lists for the event.

**When:** on the day, before or right after walking on stage. Tag the commit
`main` points at when the talk starts. An Ignite cannot be adapted on stage, so
the delivered artifact is the talk, and the next organizer will ask which one
was on screen.

**What the annotation carries,** one line each:

- `Event:` the event name and its registry id
- `Date:` the date, slot time with its time zone, room and format
- `Deck:` the deck name and Google Slides file id actually presented, with the
  file's last-modified time. The decks are native Google Slides, not files in
  this repo, so the tag cannot carry the deck itself; the id and timestamp are
  what pin it.
- `Commit:` `exact` or `approximate`, and why
- `Evidence:` where the deck version and the commit come from

Write the annotation to `delivery-tags/<event-id>.txt` and commit it, so the tag
can be rebuilt from this repo if the clone that made it is lost before the
push. Tag with a fixed tagger date and `--cleanup=verbatim`, so the tag object
is the file byte for byte:

```bash
GIT_COMMITTER_DATE='<epoch> +0000' git tag -a --cleanup=verbatim \
  delivered/<event-id> <commit> -F delivery-tags/<event-id>.txt
git push origin delivered/<event-id>
```

Without a clone that can push, the same object is made on GitHub with
`gh api repos/peopleforrester/the-day-claude-code-deleted-my-cluster/git/tags`
(fields `tag`, `object` as the full commit SHA, `type=commit`, `message` read
with `-F message=@delivery-tags/<event-id>.txt`, and `tagger[name]`,
`tagger[email]`, `tagger[date]` as the local tag has them), then `.../git/refs`
with `ref=refs/tags/delivered/<event-id>` and `sha` as the tag object's SHA.
GitHub refuses the ref if the object it made differs from the local one.

Then open an issue on `peopleforrester/conference-management` asking for the
tag to be recorded as the event's `delivered_tag`, with this repo in the event's
`repos`, and add a row below whose "Reported in" cell names that issue. That
issue is how `conference-management` learns of the tag; a tag no issue names is
not reported. Adding to an open issue already asking for other tags counts, as
long as its body or a comment names the tag and the event id.

### Tags so far

| Tag | Commit | Deck presented | Commit is | Reported in |
|---|---|---|---|---|
| `delivered/devopsdays-atlanta-2026` | `e8d5a60` | `devopsdays-atlanta-ignite-v5-repo-with-notes`, `1F8QaWE3-JETvsnklZAZwsK-0KCMURkHzW1AxYKSmFpw` | approximate | `peopleforrester/conference-knowledge#205` |
| `delivered/devopsdays-portland-2026` | `3c3cb28` | `devopsdays-portland-ignite-arcade-v7-with-notes`, `1e8pZupiww6PlAjrMMhU22vCJsN_e9zmmrd5rp-OmA54` | exact | `peopleforrester/conference-knowledge#205` |
| `delivered/sreday-austin-2026` | `aedb2e2` | `sreday-austin-2026-deck-arcade.pptx`, `1l0Ql3MW3DsrK32x8RrZKa6MVi7A9wxc2` | approximate | `peopleforrester/conference-knowledge#205` |

Atlanta and Portland were tagged retroactively on 2026-10-31 (issue #9), and
SREday Austin the same day (issue #30). Each tag was made in a run's clone; none
is on the GitHub remote yet, and the push is escalated from each issue. #9's
clone was lost before its push ran, so Atlanta and Portland were recreated
under issue #44 from `delivery-tags/`, tagger `hecaton <hecaton@localhost>`
at `2026-10-31T16:00:00Z` (`1793462400 +0000`). Their push is escalated from
issue #44 as `gh api` calls, and the tag objects it must produce are:

- `delivered/devopsdays-atlanta-2026`: tag object `578f7ab1e0f360501b72018fd7c1e0f093421253`
- `delivered/devopsdays-portland-2026`: tag object `1ba778c6824f62cee8b5ef9fdf8fff3894c35401`

SREday Austin's annotation is in #30's escalation, not in `delivery-tags/`. All
three are reported on conference-knowledge#205: Atlanta and Portland in its
body, SREday Austin in a comment added from #30, because no separate issue was
filed for it. That issue waits on the push, since `check_registry.py` reports a
`delivered_tag` missing until the tag is on GitHub. It was transferred with the
registry on 2026-12-04 and is now `peopleforrester/conference-management#160`;
its old address redirects there.

**Atlanta is approximate** because this repo did not hold the Atlanta material
when the talk was given on 2026-04-21. Its only commit then was the SREday Texas
scaffold, `1979c17`; the Ignite lived in
`peopleforrester/DevOpsDaysAtlanta_2026_Cluster_Destruction_Ignite`. `e8d5a60`
is the first commit here that carries what Atlanta delivered: the incident
forensics and the three-layer install. The deck is the file whose link was sent
to the organizers on 2026-04-20 at 16:57 CDT; it was last modified
2026-04-20T21:54:07Z and has not changed since. The PDF export of the same deck
sits at the root of the Atlanta repo. Nothing records which copy the organizers
put on screen.

**Portland is exact.** `3c3cb28` is the last commit before the 13:50 PT slot
(committed 13:48 PT); the next commit is dated 2026-09-17. The deck was renamed
to v7 and re-sent to the organizers at 10:00 PT on the day, with PDF and PPTX
attached, and they confirmed the update at 10:51 PT. The file was last modified
2026-09-10T16:20:58Z, before the email, and has not changed since.
`presentations/portland-v6-plan.md` records what changed from v6.

The deck named `devopsdays-atlanta-ignite-arcade-v5-with-notes`
(`1Q_S2UDz1F_O8Z-sGjkLy-yIXjycb5jGkAjBK7P_y2fk`) is a copy made on 2026-09-02
during the Portland rebuild. It is not the file presented at Atlanta.

**SREday Austin is approximate.** The 30-minute talk ran 12:30 to 13:00 CDT on
2026-05-11 (17:30 to 18:00 UTC), per the registry, Michael's calendar and the
SREday repo's README. `aedb2e2` (17:23 UTC, the pre-show cleanup) is the last
commit before the slot, so it is what `main` held when the talk started; the
next, `9c7291e`, is a web upload at 18:03 UTC. Unlike the Ignites, this deck is
in the repo: `presentations/sreday-austin-2026-deck-arcade.pptx`, edited in
Google Slides as Drive file `1l0Ql3MW3DsrK32x8RrZKa6MVi7A9wxc2`, a PPTX rather
than a native Slides file. That file was last modified 2026-05-11T18:03:17Z,
three minutes after the slot ended, and has not changed since. `9c7291e`
commits it 31 seconds later, same size, and its `docProps/core.xml` carries the
same modified time.

The copy committed at `aedb2e2` (uploaded in `ebd478a` at 15:24 UTC) is not
what was on screen. The recording (`EoQ-knQKMek`, 26:34) shows slide 16 three
quarters of the way through reading "DON'T USE PROBABILISTIC AI (ALONE)", a
wording only `9c7291e` has. `9c7291e` changes slides 3, 10, 16, 17, 19 and 20
and drops the reading-list slide; only the slide 16 change is confirmed on
screen, and nothing records which edits came after the slot. The backup the
organizers were mailed at 15:18 UTC is the first upload, `3976399`, older
still. The tag stays on `aedb2e2` because the convention tags `main` at the
start; check out `9c7291e` for the deck as shown.
