# Tests: Consistency Suite

This is a documentation-only repo, so the test suite has a single
purpose: assert that the durable state files (`PROJECT_STATE.md`,
`MEMORY.md`, `README.md`, `.gitignore`) match the actual state of
the repository and its remote.

## Why

The senior review caught a real bug: `PROJECT_STATE.md` claimed the
GitHub owner was `michaelrishiforrester` while `git remote get-url
origin` reported `peopleforrester`. State-drift in durable docs is
the exact failure mode this suite exists to catch.

## Run

```
uv sync
uv run pytest
```

Or, if pytest is on `PATH`:

```
pytest
```

## What's tested

| File | What's asserted |
|---|---|
| `test_state_consistency.py` | PROJECT_STATE.md names the canonical owner/repo, which a GitHub `origin` must also match; "Next step" names both blocking inputs |
| `test_gitignore_coverage.py` | .gitignore covers deck/talk asset patterns; PDF-export policy is documented in README |
| `test_readme_layout.py` | Every directory listed in README "Repository Layout" exists on disk |
| `test_delivery_tags.py` | AGENTS.md's delivery-tag table lists Atlanta and Portland, and SREday Austin on `aedb2e2` as approximate (#30); each tag reads `delivered/<event-id>`, each row names a deck file id, says exact or approximate, and names the `peopleforrester/conference-management` or `peopleforrester/conference-knowledge` issue that reported it (all three on conference-knowledge#205, #32), and each commit is in HEAD's history; every table row parses, and the convention says to report each tag to conference-management (#95) |
| `test_repo_paths.py` | No tracked file points a `~/repos` path at a location the 2026-09-20/21 tree restructure retired (`events/`, `certifications/` and the other moved roots); AGENTS.md's framework-evolution section points at `~/repos/tech-books/agentic-covenants` and its GitHub URL, and the file names no other `~/repos` path for it (#37) |
| `test_license.py` | `LICENSE` carries CC BY 4.0 alone and `LICENSE-CODE` MIT alone; the README's License section names exactly those two and links both; the code paths it puts under `LICENSE-CODE` match the ones `LICENSE` carves out, exist, and hold every executable outside `incident/` (#54); the check reads the pre-#52 "MIT" README as a mismatch (#52) |
| `test_redactions.py` | `incident/REDACTIONS.md`'s counts match the `<REDACTED-...>` markers in `incident/session-artifacts/`, and no kubeconfig client key, kubeadm certificate key or basic-auth login is left in the clear (#26) |
| `test_post_event_transcript.py` | Each rescued Portland transcript, the delivery and the run-one and run-two run-throughs, is the original file byte for byte below its marker, names its source and caveat, and is linked from the post-event record |
| `test_deck_order_annotation.py` | The Portland recording review's real-order annotation follows the delivered v7 file's slide order (JUNIOR DEV nineteenth, #45), names each slide as the cue card does with its 15-second window, and copies each heard time from the beat table |
| `test_shell_lint.py` | Every published shell script under `hooks/`, `scripts/` and `guardrails-three-layer/` parses with `bash -n` and is clean at shellcheck error severity (shellcheck must be on `PATH`) |
| `test_workflow_templates.py` | The guardrails kit's workflow templates, the root `workflows/` and this repo's own `.github/workflows/` pin every action by full commit SHA with a version comment, drop checkout credentials, grant only read permissions at workflow level, and pin trivy-action to the v0.36.0 commit, checked against GHSA-69fq-xp46-6x23 (#27, #89); `policy-check.yml`'s Kyverno step, run against a stubbed CLI, fails when the CLI fails or applies fewer policies than the files hold (#66); `security-scan.yml` uses CodeQL Action v4 or later, uploads results only in a public repo or with `CODE_SCANNING` set, and its kube-linter and trivy-fs scripts, run as written, say "Nothing to check" without `k8s/`, fail when the linter wrote no results, and print Trivy's findings (#79); its gitleaks job runs its own scan on the push that creates `main` and in a merge queue, runs the action on every other event, gives it no event it refuses, and refuses a download with another hash (#91, #92); its trivy-fs job tells the action to keep the severity filter in a SARIF scan (#81) and names the Trivy release to install (#89) |
| `test_post_event_article.py` | The post-talk article under `post-event/the-guardrails-did-not-cover-it/` quotes the 2026 session record verbatim, never says the 250 were deleted outside the quoted abstract, carries no em-dashes or en-dashes, uses American spellings, links both Ignite recordings (#36), and never quotes the Portland recording's description |
| `test_hooks.py` | The enforcement hooks return their documented verdicts: sensitive-file and PRD-issue blocks, the ABOUTME warning, the Layer 1 commit-msg, pre-commit and pre-push gates, with `etcd --force-new-cluster` among the lines pre-commit refuses (#71), the tiered `hooks/git` pre-commit and pre-push against stubbed linters and test runners, and `check-talk-video.sh` against a stubbed `yt-dlp`; the `session-start.sh` re-anchor block after a compaction, on a clean tree and a 20,000-file dirty one, and the README wiring no hook it does not publish (#49), and the commit-message checks on commands and messages longer than a pipe buffer, the attribution library under pipefail (#34) |
| `test_layer3_hooks.py` | Every command the Layer 3 template's `settings.json` runs is a script in its `.claude/hooks/` that git tracks as executable; `prompt-secret-scan.sh` uses Layer 1's eight secret patterns, blocks a prompt carrying any of them without echoing the value, and lets clean and empty prompts through (#47); no hook names a system tempdir, `stop-run-tests.sh` writes each stubbed suite's output to the project's `tmp/claude-tests.log` and a `tmp/` it creates ignores itself, and `block-destructive-bash.sh` denies `netplan apply` until `tmp/netplan-backup-*.yaml` exists in the project (#48) |
| `test_layer3_cluster_guard.py` | The Layer 3 kit's Bash guards, run as `settings.json` wires them with Claude Code's JSON on stdin, deny or ask on every command in #62 and on its respellings (flags before the verb, wrappers, chains, quoting, `$(...)`, heredocs) and pass read-only ones; an ask becomes a deny under `bypassPermissions`; `permission-auto-decide.sh` never answers an ask and fast-allows one plain command only; both guards block the call when `jq` is missing or they cannot read their input; every command in the kit README's "What the hooks block" is stopped and every one in "Ways around that remain" passes |
| `test_layer3_bash_guard.py` | `block-destructive-bash.sh`, run the same way, denies every command it lists in any spelling (`rm -r -f`, `rm --recursive --force`, `kubeadm --v=5 reset`) and behind wrappers, chains and nesting; a commit message, a heredoc or a quoted string that only mentions one passes (#63); either guard exits 2 without `lib/read-command.sh` |
| `test_tmp_root.py` | A child pytest run with no `--basetemp` gets its `tmp_path` under the checkout's `tmp/pytest-<random>/basetemp`, git started there finds no repository, and the run's directory is gone when it ends; a given `--basetemp` is left alone; `.gitignore` itself covers `tmp/` (#48) |
| `test_tmp_waivers.py` | 133 lines in 37 files under `incident/session-artifacts/` end with the one `tmp-ok:` comment `incident/REDACTIONS.md` quotes, each on a shell line naming a system tempdir, and the recovered text of those lines matches a pinned digest (#48) |
| `test_guardrails_kit.py` | The kit's `install-layer-2.sh` applies all of Layer 2 when Kyverno's `ValidatingPolicy` CRD is there, and exits 3 with nothing applied when it is not (#68); it applies the ValidatingAdmissionPolicy when a long `kubectl api-resources` listing names it, or when discovery partly fails, and skips it when absent; `evaluate.sh` passes its Kyverno check on `ValidatingPolicy` objects and says how many enforce (#68), passes the Falco, ai-workspace and workflow checks and reaches the cluster-admin audit when each listing matches early and runs on long past it (#34), and passes branch protection for a `main` with classic protection or with a ruleset rule that refuses a direct push, the kit's own ruleset included, and reports MISS for one with neither (#82). kubectl, gh and pre-commit are stubbed |
| `test_kit_empty_repo_install.py` | `START_HERE.md`'s own Layer 1 and Layer 3 commands, read from the document, run in order in a repo made with `git init`, with the `dev` group's pinned `pre-commit` on `PATH` and without it: each exits 0, the verify step's commit is refused with the text after `# expect:`, and `evaluate.sh` gives the scores the guide quotes with only branch protection and `~/.claude/settings.json` open. The Layer 1 README and `install-hooks.sh` give the same verify step, and `install-layer-1.sh` then `install-layer-3.sh` reach the same scores (#65); `install-layer-1.sh` prints the commit, the push, branch protection and the pull request in the guide's order (#83); `install-layer-3.sh` says what the guide says to do when `main` is protected, and the git commands it prints put the hooks on a branch of a bare repo whose hook refuses `main` (#85); the closing paragraphs of `START_HERE.md` and `three-layers.md` name only Layers 1 and 3, each run against the command the paragraph gives and shown to refuse it (#71, #76); the kit README's incident section says the same of those two for both commands, and that Layer 2 raises an alert once the process has started (#76) |
| `test_kit_branch_protection.py` | The JSON that `START_HERE.md`'s Path A command makes `gh` send holds the four fields GitHub requires, with every nested field in gh's `key[subkey]` form, and the guide pushes before it protects `main` (#70); every check Path A or the Terraform ruleset requires is the name of exactly one job in the kit's workflows, and that job runs on every pull request into `main`; the ruleset takes checks from GitHub Actions alone, protects `main`, has no rule that needs a bypass, signed commits or an organization, and requires the checks the guide lists; `gitleaks` is passed the license secret the guide names (#78); each live suite in `e2e_github/` fails before any push when no repo is named, the repo has commits, or `gh` is not its admin |
| `test_kit_falco_docs.py` | The Falco install commands in the kit's `README.md`, `START_HERE.md` and `install-layer-2.sh` pin the same chart and load the same values and rules files; the README's table and `three-layers.md` name every rule in the rules file, with its priority and whether the install makes it live (#67) |
| `test_kit_falco_sockets.py` | The kit's Falco list of container runtime sockets names Docker's, containerd's, CRI-O's and k3s's under both `/run` and `/var/run` and nothing else (#86), and the runtime socket rule's condition matches each path as an `open` leaves it in `fd.name` and as a `connect` does, after two kernel addresses, and no other path (#87) |
| `test_kit_layer2_docs.py` | The kit's `START_HERE.md`, `layer-2-kubernetes/README.md` and `install-layer-2.sh` name the same Kubernetes, Kyverno and Falco versions, every `helm` install in them pins its chart to those, and the live suites' node image, `evaluate.sh`'s hints and `policy-check.yml`'s Kyverno release match; `START_HERE.md` gives the README's Layer 2 commands and the installer prints them; the enforce step turns all six policies to `Deny`; every verify step says who answers in audit and in enforce mode, and one that audit mode lets through is a dry run; no kit file mentions `validationFailureAction` or `ClusterPolicy` (#68) |
| `test_kit_layer2_e2e_guard.py` | `e2e/test_kit_layer2_live.py` and the `test_kit_falco_live.py` in `e2e/` and in `e2e_rootful/`, each run in a child pytest with its tools stubbed, fail and name what is missing when `docker`, `kind`, `kubectl` or `helm` is off `PATH` or docker does not answer; when its setup fails it deletes the cluster it named, and no command sees any kubeconfig but its own (#66), nor Helm any repository list or cache but its own (#67); the rootful suite also fails on rootless docker before it makes a cluster (#67) |
| `test_kit_falco_failure_report.py` | When a check on Falco fails in a live suite, the failure carries the release's pods, Falco's log and the log of the init container that downloads its stock rules, and a check that passes asks `kubectl` for nothing (#75) |
| `test_rootful_workflow.py` | `.github/workflows/falco-rootful.yml` runs `uv run pytest -q e2e_rootful` on `ubuntu-24.04`, weekly, by hand and on the paths the suite tests; it pins kind, kubectl and helm by version and SHA-256, and its install step, run with a stubbed `curl`, fails when a download is another file (#75) |
| `test_kit_code_scanning_workflow.py` | `.github/workflows/kit-code-scanning.yml` holds the `checkov` job of the kit's `security-scan.yml`, equal to it in every key except a sparse checkout of the kit's Layer 1, and runs by hand and when Layer 1 changes (#79) |
| `test_e2e_declaration.py` | AGENTS.md declares the E2E command exactly once, its suite in `e2e/` sits outside the Test command's `testpaths`, and the `e2e` group pins `yt-dlp` |
| `test_e2e_template.py` | Each `workflows/` template's pytest step, run under GitHub's default `bash -e` against a stubbed `uv`, fails when the suite exits 1, 2, 4 or 5 (no tests collected) and passes on 0; no step carries `\|\|`, `set +e`, `exit 0` or `continue-on-error`, and `e2e.yml`'s pytest command has no fallback (#42) |

## The E2E suite

`e2e/` holds the checks that need live services, run with
`uv run --group e2e pytest -q e2e` (the `E2E command:` in AGENTS.md). They
need the network, the `e2e` group's pinned `yt-dlp`, and `gh` with read access
to the private `peopleforrester/conference-knowledge`,
`peopleforrester/conference-management`, `peopleforrester/llm-coding-workflow` and `peopleforrester/scripts-knowledge`.
`test_kit_layer2_live.py` and `test_kit_falco_live.py` need `docker`, `kind`,
`kubectl` and `helm` instead of `gh`; each takes three to four minutes, most of
it building its cluster. All of them fail rather than skip when something is missing.

| File | What's asserted |
|---|---|
| `e2e/test_recordings_live.py` | Every YouTube link in the README's "Given at" table resolves and is titled as this talk; `scripts/check-talk-video.sh`, unstubbed, reads FOUND for the Portland Ignite alone on the live channel |
| `e2e/test_tag_reports_live.py` | Each tag in AGENTS.md's "Tags so far" table is named, with its event id, in the body or a comment of the issue its "Reported in" cell cites, read live through `gh` (#32), wherever that issue has been transferred (#95) |
| `e2e/test_extractor_sync_live.py` | `hooks/claude-code/lib/extract_commit_message.py` below its header comment is byte for byte the live `scripts/git-hooks/lib/extract_commit_message.py` on llm-coding-workflow's `staging` and at the commit its header names, read through `gh`, and its header only adds comment lines to the live one (#51) |
| `e2e/test_tmp_check_live.py` | scripts-knowledge's live `sk-tmp-check` (with the `tmp_writes.py` and `shell_text.py` it runs), fetched from `main` through `gh` into the checkout's `tmp/` and run at the repo root, runs and prints no "a system tempdir path" finding; a probe `/tmp` path still draws that wording, so a reworded checker fails rather than passing unread (#57) |
| `e2e/test_kit_layer2_live.py` | `START_HERE.md`'s Layer 2 install and apply blocks, run once each on an empty kind cluster with Falco's kernel probe turned off, leave the documented versions running, every Kyverno and Falco pod Ready and every policy, VAP, RBAC and NetworkPolicy object there; its enforce block puts all six policies in `Deny`; every verify step in the kit's README but the last, which needs the probe, shows the text it quotes and the component it names in both modes; audit hits show up in the places the README's table lists; `install-layer-2.sh` exits 3 before Kyverno is there and applies the same files after; `evaluate.sh` counts the policies in both modes (#68). The five Kyverno files are `policies.kyverno.io/v1`, audit, and report ready; set to `Deny`, each refuses its bad case by name and allows an ordinary request, still covers every namespace, path, role and pod controller the `ClusterPolicy` versions did, and 01 and 05 let `break-glass-admin` through; every pod of the documented Falco install is admitted with the VAP applied too, and 02 refuses anything wider than the four read-only host paths it allows Falco (#67); 02 refuses each listed path with extra slashes, a dot segment or no leading slash, and a path below each directory it covers whole (#74); `policy-check.yml`'s Kyverno step passes and fails as it should on the CLI release it pins (#66) |
| `e2e/test_kit_pre_commit_live.py` | `pre-commit run --all-files`, with the `dev` group's pinned `pre-commit` and the tools the kit's config pins, exits 0 on a branch of a repo holding only what `install-layer-1.sh` and `install-layer-3.sh` copy and Path B's Terraform file, with every check but kube-linter reading a file; checkov fails once a privileged pod is added (#72) |
| `e2e/test_kit_trivy_live.py` | `security-scan.yml`'s trivy-fs scan, run through the scripts of the trivy-action commit it pins and the Trivy release the job names, passes on a pod whose findings are all MEDIUM or LOW and fails on one with a HIGH finding, reporting that severity alone (#81), and skips no downloaded rule for needing a newer Trivy (#89) |
| `e2e/test_kit_gitleaks_live.py` | The gitleaks job's own scan step in `security-scan.yml`, run as written with the release it downloads. On a new repo's first push it passes two clean commits and reads both, and fails on a secret in the first commit, a later one or a merged branch, though the last commit no longer holds it (#91). In a merge queue it reads the queued commits alone, passes clean ones, and fails on a secret in any of them or when git cannot find the commit the queue built on (#92) |
| `e2e/test_kit_falco_rules.py` | The Falco release of the chart version the README pins, run from its image, validates the kit's rules file with no error and no deprecated-item warning, and loads from it exactly the rules the README calls live (#67) |
| `e2e/test_kit_falco_live.py` | The README's Falco steps, with one setting added that turns Falco's kernel probe off, run on a kind cluster beside the policies and the VAP: the running Falco loaded the nine live rules, its pods come back Ready with the five policies in `Deny`, and a privileged pod in `default` is refused. With the probe off no rule can fire, so this suite says nothing about events (#67) |

`e2e/kit_cluster.py` holds the clusters the live kit suites build,
`e2e/kit_falco_cluster.py` the checks both live Falco suites make on it, and
`e2e/kit_falco.py` reads the Falco install command and rule lists out of the
documents. `e2e/kit_layer2_docs.py` reads the tested versions and the Layer 2
install, watch, enforce and verify steps.

## The rootful suite

`e2e_rootful/test_kit_falco_live.py`, run with `uv run pytest -q e2e_rootful`,
needs what the kit's other live tests need and rootful Docker, because Falco's
eBPF probe loads for real root alone. The dispatcher's hosts are rootless, so no
declared command runs it. It fails, and does not skip, on a rootless engine.

`.github/workflows/falco-rootful.yml` runs it on a GitHub-hosted runner every
Monday, by hand, and when the kit's Layer 2, `e2e/kit_*.py`, the suite or the
workflow changes on `staging` or `main`. GitHub turns a public repo's schedule off
after 60 days without activity, and the Actions tab turns it on again. The suite
passes there (`decisions.md`, #75, #87).

It applies the policies and the VAP, runs the README's Falco steps as written, and checks
that the running Falco loaded the nine live rules, that its pods come back Ready
with the five policies in `Deny`, that a privileged pod in `default` is refused,
and that a harmless program named `kubeadm`, run with `reset` and a marker on the
host and again in a pod, draws an `Emergency` event carrying that marker (#67). A
pod that serves each path in the kit's list of runtime sockets from its own
filesystem and connects to it has to draw a `Critical` event for every one, with
the pod's name (#87). It also runs the README's last verify step as written, in audit
and in enforce mode, and looks for the text it quotes (#68).

## The GitHub suites

`e2e_github/test_branch_protection_live.py`, run with
`KIT_EMPTY_GITHUB_REPO=owner/name uv run pytest -q -rP e2e_github/test_branch_protection_live.py`, pushes to the
repo it is given and protects its `main`, so no declared command runs it. It
fails when the variable is unset, the repo has a commit, or `gh` is not its admin.

Its branch protection checks passed on GitHub on 2026-12-25, on a private repo
(`decisions.md`, #70), and its scan checks on another private repo the same day (#79).
All six passed on a third on 2026-12-26, with the `trivy-fs` job on Trivy v0.77.0 (#90).
With the check of the first push added, all seven passed at `3eee632` on a fourth that day, and
at `9a179e5` on a fifth, after #92 changed the `gitleaks` job (#91).
All seven passed again on a sixth on 2026-12-27, at `dd6c6e0`, which made Path A name the app
each required check comes from (`decisions.md`, #94). The suite has not been run on a public
repo, which only Michael may create.
`.github/workflows/kit-code-scanning.yml` runs the kit's `checkov` job and its upload in
this repo, which is public.

It runs `START_HERE.md`'s Layer 1 section, its push and Path A as written, and checks
that Path A exits 0, that `main` then requires the checks the guide names, and that
`evaluate.sh` reports PASS for branch protection. It checks that every `security-scan` job
passed on the first push to `main`, and that `gitleaks` read as many commits as were
pushed (#91). It then commits the Layer 3
section on a branch, opens a pull request, and checks that each required check was
matched to a finished `security-scan` job (#70). Every `security-scan` job must pass
there, since the repo holds only the kit's files. On a public repo the checkov and
trivy-fs results must be listed by GitHub's code scanning API for that pull
request. On a private one the upload step must be skipped. A second pull request
adds a privileged pod, and checkov must fail in its scan step and name the rule in
the job's log (#79).

`e2e_github/test_ruleset_live.py`, run with
`KIT_EMPTY_TERRAFORM_REPO=owner/name uv run pytest -q -rP e2e_github/test_ruleset_live.py`,
does the same for Path B on an empty repo of its own, and needs `terraform` as well. It
copies the Terraform file, changes the repository name and nothing else, and runs
the guide's `terraform apply`, answering `yes`. It checks that the command exits 0, that
`main` then has the file's rules and required checks, that `evaluate.sh` reports PASS
for branch protection with no classic protection there (#82), and that a pull request
matches each required check to the job of that name, finished and passed. It passed on
GitHub on 2026-12-25, on a private repo, before it had the `evaluate.sh` check (#78), and
with that check on two others on 2026-12-26, the second after the `gitleaks` job changed
(`decisions.md`, #90, #93).

`e2e_github/test_first_push_secret_live.py`, run with
`KIT_EMPTY_SECRET_REPO=owner/name uv run pytest -q -rP e2e_github/test_first_push_secret_live.py`,
needs a third empty repo. It follows the Layer 1 section, commits a made-up secret and removes
it, then makes the first push, and checks that `gitleaks` fails, names the commit and
does not print the secret (#91). It passed on GitHub on 2026-12-26, at `3eee632` and
again at `9a179e5`, each time on a new private repo.

## Adding tests

When a new durable-state claim is added (e.g. a new section in
`MEMORY.md` that references the remote, or a new directory promised
in `README.md`), add a test asserting the claim is consistent with
reality. The point of this suite is to prevent the kind of drift
that creeps in when only humans are checking.
