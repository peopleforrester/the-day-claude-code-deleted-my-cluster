# Layer 1: Git + CI

**Build first. Free. Catches destructive intentions at commit time, before
any infrastructure touches the change.**

Two halves:

- **Client-side (fast, advisory).** Runs on the developer's machine. Keeps
  feedback under 10 seconds. `--no-verify` can bypass it, that's fine.
- **Server-side (authoritative).** Runs on GitHub's runners. Required status
  checks, branch protection, and a merge queue where GitHub offers one.
  `--no-verify` is irrelevant here.

Client-side is the coffee sip. Server-side is the bouncer at the door.

---

## Files in this directory

```
.githooks/
  pre-commit                        destructive patterns, secrets, hostpath wipes
  commit-msg                        Conventional Commits + human Reviewed-by for AI commits
  pre-push                          protected-branch push guard, gitleaks protect
.pre-commit-config.yaml             pre-commit framework orchestration
scripts/install-hooks.sh            one-shot installer
terraform/branch-protection.tf      GitHub ruleset as code (preferred)
.github/
  CODEOWNERS                        required reviewers per path
  workflows/
    security-scan.yml               checkov, trivy-fs, gitleaks, kube-linter, kubesec
    policy-check.yml                conftest (OPA/Rego), kyverno CLI validation
    pr-validation.yml               title, AI-content detection, tamper-check
    merge-queue.yml                 merge_group all-green gate
policy/deny-destructive.rego        example OPA/Rego policy, in Rego v1 (conftest 0.60.0 or later)
```

## Install

```bash
cp -r .githooks ../.githooks
cp    .pre-commit-config.yaml ../.pre-commit-config.yaml
cp -r .github/ ../.github
cp -r scripts  ../scripts
chmod +x ../.githooks/* ../scripts/install-hooks.sh
../scripts/install-hooks.sh
```

Then set branch protection on `main` (either via `gh api` or the
`terraform/branch-protection.tf` in this directory, see the top-level
[START_HERE.md](../START_HERE.md) minute 20-25).

## Verify

```bash
# Should reject this commit
echo 'kubectl delete ns kube-system' > bad.sh
git add bad.sh
git commit -m "feat: trigger the destructive-pattern guard"
# expect: x BLOCKED: Destructive pattern in bad.sh
git rm -q -f bad.sh
```

## The pre-commit framework

`install-hooks.sh` points `core.hooksPath` at `.githooks/`, and git runs hooks
from that directory only. `pre-commit install` refuses to run while
`core.hooksPath` is set, so the checks in `.pre-commit-config.yaml` do not run
on each commit. Run them on your staged files with `pre-commit run`, on a branch:
the `no-commit-to-branch` check fails on `main`.

## What each hook catches

| Hook         | Blocks                                                                 |
|--------------|------------------------------------------------------------------------|
| pre-commit   | `rm -rf`, `kubeadm reset`, `etcd --force-new-cluster` (and `etcdctl`), AWS/GH/Slack keys, `mkfs`, chmod 777 / |
| commit-msg   | non-Conventional messages; AI-coauthored commits without `Reviewed-by` |
| pre-push     | force-push to protected refs; gitleaks on push range                   |

## The `--no-verify` answer

Client hooks can be skipped. **Don't treat them as enforcement.** The real
enforcement is the required status checks on GitHub (`.github/workflows/*.yml`)
and the branch protection ruleset (`terraform/branch-protection.tf`). Those
run on GitHub's infrastructure, not the developer's laptop, and cannot be
bypassed by any local flag.

## Where the scan results go

In a public repo, `security-scan.yml` uploads the checkov, trivy-fs and
kube-linter results to GitHub code scanning. In a private repo it uploads them
only when the Actions variable `CODE_SCANNING` is `true`, because GitHub refuses
them there without GitHub Code Security. The scans run either way, and the job's
log lists their findings.

checkov fails its job on any finding. trivy-fs fails on a HIGH or CRITICAL one and
leaves lower ones out of its results. kube-linter reports findings without failing. It lints `k8s/`, and says "Nothing to check" in a repo that has none.

## Performance budget

Developers disable slow hooks. **Target: under 10 seconds for pre-commit.**

- Scope scans to `git diff --cached --name-only --diff-filter=ACMR`
- Skip binaries with `file --mime | grep charset=binary`
- Fast local: yamllint, shellcheck, actionlint, gitleaks (staged)
- Slow CI-only: checkov full-tree, trivy vuln DB, kube-linter

## Canonical reference

Full rationale, threat model, and edge cases: [../three-layers.md](../three-layers.md)
