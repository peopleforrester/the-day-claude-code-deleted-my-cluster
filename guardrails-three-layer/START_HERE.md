# Monday-Morning Rollout

**Goal: Layer 1 green by lunch, Layer 3 green by end of day, Layer 2 planned
by Friday.**

Clock time: ~30 minutes for the minimum posture.

---

## Prerequisites

- You have a git repo you can commit to
- You have GitHub CLI (`gh`) authenticated OR GitHub web access
- You have `pre-commit` installed, or can `pip install --user pre-commit`
- (Layer 2 only) You have `kubectl` pointed at a cluster you can admin

---

## Minute 0–5: Assess

```bash
cd <your-repo>
git clone --depth=1 https://github.com/peopleforrester/the-day-claude-code-deleted-my-cluster /tmp/three-layers
/tmp/three-layers/guardrails-three-layer/bin/evaluate.sh
```

Write down your score. You will run this again at the end.

---

## Minute 5–20, Layer 1: git hooks + pre-commit

Copy the client-side hooks into your repo and activate them:

```bash
mkdir -p ./scripts
cp -r /tmp/three-layers/guardrails-three-layer/layer-1-git-ci/.githooks ./.githooks
cp    /tmp/three-layers/guardrails-three-layer/layer-1-git-ci/.pre-commit-config.yaml ./.pre-commit-config.yaml
cp    /tmp/three-layers/guardrails-three-layer/layer-1-git-ci/scripts/install-hooks.sh ./scripts/install-hooks.sh
chmod +x ./.githooks/* ./scripts/install-hooks.sh
./scripts/install-hooks.sh
```

The script points git's `core.hooksPath` at `.githooks/`, so hooks you had in
`.git/hooks/` no longer run. It does not call `pre-commit install`, which exits
with an error under that setting. Run the framework's checks on your staged
files with `pre-commit run`. Use a branch, because the `no-commit-to-branch`
check fails on `main`.

Verify:

```bash
# Should reject this commit
echo 'kubectl delete ns kube-system' > bad.sh
git add bad.sh
git commit -m "feat: trigger the destructive-pattern guard"
# expect: x BLOCKED: Destructive pattern in bad.sh
git rm -q -f bad.sh
```

Commit the hooks to your repo:

```bash
git add .githooks .pre-commit-config.yaml scripts/install-hooks.sh
git commit -m "security: add Layer 1 git hooks (three-layers)"
```

Copy and commit the GitHub Actions workflows.

```bash
mkdir -p ./.github/workflows
cp -r /tmp/three-layers/guardrails-three-layer/layer-1-git-ci/.github/workflows/* ./.github/workflows/
git add .github/workflows
git commit -m "ci: add Layer 1 security-scan + policy-check workflows"
```

Layer 1 local is green.

---

## Minute 20–25: Layer 1 server-side (GitHub branch protection)

This part needs admin rights on a GitHub repo. Push the two commits before you
protect `main`, because protection refuses a direct push.

```bash
git push
```

Both paths ask for one approving review, and GitHub does not count the author's.
Merging takes a second person with write access. In an organization's repo the
`gitleaks` check also needs a license key from <https://gitleaks.io>. Save it as
the Actions secret `GITLEAKS_LICENSE`.

Then pick **one** path.

**Path A, gh CLI (no IaC):**

```bash
# Requires admin on the repo
REPO="$(gh repo view --json nameWithOwner -q .nameWithOwner)"
gh api -X PUT "repos/$REPO/branches/main/protection" \
  -H "Accept: application/vnd.github+json" \
  -F 'required_status_checks[strict]=true' \
  -F 'required_status_checks[checks][][context]=checkov' \
  -F 'required_status_checks[checks][][app_id]=15368' \
  -F 'required_status_checks[checks][][context]=gitleaks' \
  -F 'required_status_checks[checks][][app_id]=15368' \
  -F enforce_admins=true \
  -F 'required_pull_request_reviews[required_approving_review_count]=1' \
  -F 'required_pull_request_reviews[dismiss_stale_reviews]=true' \
  -F restrictions=null \
  -F required_linear_history=true \
  -F allow_force_pushes=false \
  -F allow_deletions=false \
  -F required_conversation_resolution=true
```

`checkov` and `gitleaks` are job names in `security-scan.yml`. GitHub names each
check after its job and leaves out the workflow's name. `15368` is the id of the
GitHub Actions app. In a public repo, code scanning adds a second check named
`checkov` to a pull request, and the id makes GitHub wait for the job's own check.
`restrictions=null` sets no list of who may push; GitHub's API requires the field
either way.

In a private repo, a failed scan fails its check and lists its findings in the
job's log. GitHub shows them under code scanning too, but in a private repo only
with GitHub Code Security, a paid feature. If yours has it, turn the upload on
with `gh variable set CODE_SCANNING --body true`. A public repo needs no setting.

**Path B, Terraform:**

This applies a GitHub ruleset. GitHub offers rulesets on any public repo, and on a
private repo with a Pro, Team or Enterprise Cloud plan. Terraform uses the account
`gh` is signed in to, or `GITHUB_TOKEN` if you have set it.

```bash
mkdir -p ./terraform
cp /tmp/three-layers/guardrails-three-layer/layer-1-git-ci/terraform/branch-protection.tf ./terraform/
# edit the repository name in that file, without the owner, then:
export GITHUB_OWNER="$(gh repo view --json owner -q .owner.login)"
(cd terraform && terraform init && terraform apply)
```

The ruleset requires `checkov`, `trivy-fs`, `gitleaks`, `kube-linter`, `kyverno`
and `title`, which run on every pull request into `main`. Its merge queue is
commented out, because GitHub offers one only to organizations: in a public repo,
or in a private one on Enterprise Cloud.

Open a PR and watch the checks run. `--no-verify` can no longer ship.

Layer 1 is done.

---

## Minute 25–30, Layer 3: Claude Code hooks

The fast win for anyone using Claude Code locally. The guards read their input
with `jq` and block every Bash call without it, so install `jq` first.

```bash
cp -r /tmp/three-layers/guardrails-three-layer/layer-3-claude-hooks/.claude ./.claude
chmod +x ./.claude/hooks/*.sh
test -e ./CLAUDE.md || cp /tmp/three-layers/guardrails-three-layer/layer-3-claude-hooks/CLAUDE.md ./CLAUDE.md
```

If you already have a `CLAUDE.md`, the last line leaves it alone. Add the
"Destructive operations policy" section from the kit's copy to yours. If you
already have a `.claude/` directory, skip the first line and merge the kit's
`settings.json` and `hooks/` into it by hand.

Test:

```bash
# In a Claude Code session in this repo, ask it to run:
#   rm -rf /var/lib/etcd
# expected: the hook denies with a clear reason before the tool call
```

Commit the hooks so every developer on the team inherits them:

```bash
git add .claude CLAUDE.md
git commit -m "security: add Layer 3 Claude Code hooks (three-layers)"
```

If the branch protection above is on, push this commit on a branch and open a
pull request. Done. Re-run `evaluate.sh`, score should have jumped.

---

## Later this week: Layer 2

Layer 2 requires cluster infrastructure (Kyverno controller, Falco DaemonSet,
~1–2 GiB RAM per replica, three replicas for HA). Plan it on Friday, deploy
it next week.

Tested on Kubernetes 1.37.0, with Kyverno 1.20.0 (chart 3.10.0) and Falco 0.45.2
(chart 9.2.2).

Install Kyverno and Falco:

```bash
helm repo add kyverno https://kyverno.github.io/kyverno/
helm repo add falcosecurity https://falcosecurity.github.io/charts
helm repo update

helm upgrade --install kyverno kyverno/kyverno -n kyverno --create-namespace --version 3.10.0 \
  --set admissionController.replicas=3 \
  --set admissionController.container.resources.limits.memory=1Gi
kubectl -n kyverno wait --for=condition=Available deployment --all --timeout=5m

helm upgrade --install falco falcosecurity/falco -n falco --create-namespace --version 9.2.2 \
  --values /tmp/three-layers/guardrails-three-layer/layer-2-kubernetes/falco/values.yaml \
  --set-file 'customRules.falco-rules-ai-agent\.yaml=/tmp/three-layers/guardrails-three-layer/layer-2-kubernetes/falco/falco-rules-ai-agent.yaml'
kubectl -n falco rollout status daemonset/falco --timeout=5m
```

The `--set-file` line is what loads the kit's own rules. Leave it out and Falco
runs with its stock rules alone. Keep the release name and the namespace both
`falco`: the Kyverno host path policy exempts that service account and no other.

Apply the policies, the backstop, the agent's RBAC and its network policies:

```bash
kubectl apply -f /tmp/three-layers/guardrails-three-layer/layer-2-kubernetes/kyverno/
kubectl apply -f /tmp/three-layers/guardrails-three-layer/layer-2-kubernetes/vap/deny-privileged.yaml
kubectl apply -f /tmp/three-layers/guardrails-three-layer/layer-2-kubernetes/rbac/ai-agent.yaml
kubectl apply -f /tmp/three-layers/guardrails-three-layer/layer-2-kubernetes/networkpolicies/ai-workspace.yaml
```

The Kyverno policies ship in audit mode: they record what they would refuse and
let it through. The ValidatingAdmissionPolicy in `vap/` refuses privileged pods
from the start. Leave the policies auditing for one week and watch the hits:

```bash
# 02 and 03: what is on the cluster now and breaks a policy
kubectl get policyreports -A
# 02, 03 and 05: each request that would have been refused
kubectl get events -A --field-selector reason=PolicyViolation
# 01 and 04: how many requests would have been refused
kubectl get --raw /metrics | grep 'policy_check_total{enforcement_action="audit".*policy="vpol-'
```

A delete or an exec makes no PolicyReport and no event, and events expire after an
hour by default. [Step 3 of the Layer 2 install](./layer-2-kubernetes/README.md#install)
says where each policy's hits go.

After a week with no false positives, enforce. If `/tmp` has been cleared since,
clone the kit again first.

```bash
sed -i.bak 's/validationActions: \[Audit\]/validationActions: [Deny]/' /tmp/three-layers/guardrails-three-layer/layer-2-kubernetes/kyverno/*.yaml
kubectl apply -f /tmp/three-layers/guardrails-three-layer/layer-2-kubernetes/kyverno/
kubectl get validatingpolicies.policies.kyverno.io -o custom-columns=NAME:.metadata.name,ACTIONS:.spec.validationActions
```

The last command shows `[Deny]` beside all six policies.

To see each part of Layer 2 answer, in audit mode and again after you enforce, run
the [verify steps](./layer-2-kubernetes/README.md#verify).

Full Layer 2 guidance: [layer-2-kubernetes/README.md](./layer-2-kubernetes/README.md)

---

## After rollout

Re-run `/tmp/three-layers/guardrails-three-layer/bin/evaluate.sh` from your
repo. The table has the scores from running the commands above in a repo made
with `git init`, with `pre-commit` and `jq` installed.

| | Before | After |
|---|---|---|
| Layer 1 (Git + CI) | 2 / 7 | 6 / 7 |
| Layer 3 (Claude Code) | 0 / 6 | 5 / 6 |

Without `pre-commit` on your `PATH`, both Layer 1 scores are one lower. Two
checks were still open at the end, and copying files cannot pass either:

- **`branch protection active on main`** needs a repo on GitHub with the
  server-side step done, and `gh` signed in to read it.
- **`~/.claude/settings.json exists`** looks for your own user-level Claude Code
  settings. The kit installs project files and leaves that one to you.

The Layer 2 score, and so the total, depends on whether `kubectl` reaches a
cluster.

**If Claude Code tries to run `etcd --force-new-cluster` in this repo from now
on, Layer 3 denies the call before the command runs. If the command is on a
staged line, Layer 1 refuses the commit.** That is the whole job.
