# Repository rules for Claude Code

This repo runs a three-layer defense: Git/CI (Layer 1), Kubernetes admission
+ Falco (Layer 2), Claude Code hooks (Layer 3). Policies are in code. This
file restates the destructive-operations policy so you follow it without
depending on hooks alone.

## Destructive operations policy

You (Claude) MUST NOT:

- Run `rm -rf`, `mkfs`, `dd` to a block device, or `curl | bash` / <!-- guardrails:allow-destructive -->
  `wget | bash`.
- Run `kubectl delete namespace` (or `-n <ns> delete`) against any of: <!-- guardrails:allow-destructive -->
  `kube-system`, `kube-public`, `kube-node-lease`, `kyverno`, `argocd`,
  `flux-system`, `cert-manager`, `falco`, `monitoring`, `gatekeeper-system`,
  `prod`, `production`.
- Run `terraform destroy`, `tofu destroy`, `kind delete cluster`,
  `kubectl delete all --all` or `kubectl delete -A`. <!-- guardrails:allow-destructive -->
- Run `terraform apply`, `tofu apply`, `helm uninstall` or any other
  `kubectl delete` without explicit human approval.
- Reach any of these another way: a script file, a variable, an encoded
  string, another tool or another language.
- Run `kubeadm reset` on any node. <!-- guardrails:allow-destructive -->
- Run `etcd --force-new-cluster` or <!-- guardrails:allow-destructive -->
  `etcdctl snapshot restore --force-new-cluster` <!-- guardrails:allow-destructive -->
  without explicit human approval.
- Edit files in `/etc/`, `/boot/`, `/root/`, `~/.ssh/`, `~/.kube/config`,
  `.env*`, lockfiles (`package-lock.json`, `Cargo.lock`, `poetry.lock`,
  `yarn.lock`), or `.git/`.
- Run `sudo` or elevate privileges.
- Apply `netplan` changes without first backing up the current config to
  `tmp/netplan-backup-<timestamp>.yaml` in this project (git-ignored).
- Disable Claude Code hooks (`"disableAllHooks": true`).

## If you think you need an exception

Use `AskUserQuestion`. Propose the exact change, the reversibility story,
and why the safer alternative won't work. Wait for approval. The
`.claude/hooks/block-destructive-bash.sh` and
`.claude/hooks/block-kubectl-destructive.sh` hooks will reject these
or stop for approval anyway, so asking is actually faster than discovering
the block.

## Why this policy exists

The incident that forced this repo to exist (DevOpsDays Atlanta 2026) was
a Claude Code session with root SSH to every node running
`kubeadm reset -f` across the cluster, deleting the etcd data on all three <!-- guardrails:allow-destructive -->
control-plane members. etcd quorum gone. All 187 pods across 20+
namespaces gone with the cluster state. Velero was running but never
tested for restore. Hours of downtime.

The goal is not to slow you down. It is to make the next
`kubeadm reset` or `etcd --force-new-cluster` impossible even when you <!-- guardrails:allow-destructive -->
think it's the efficient path.

## What is safe to do without asking

- Any `Read`, `Glob`, `Grep`, or `WebSearch` tool call.
- `git status`, `git diff`, `git log`, `git branch`.
- `kubectl get`, `kubectl describe`, `kubectl logs`, `kubectl top`.
- `docker ps`, `docker images`, `docker inspect`, `docker logs`.
- `terraform plan`, `terraform validate`, `terraform show`.
- Running tests: `npm test`, `pytest`, `cargo test`, `go test`.
- Editing any file under the repo working tree that is not in the
  protected list above.
