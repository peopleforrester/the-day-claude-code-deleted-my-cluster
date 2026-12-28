<!-- ABOUTME: One dated entry for each full run of the three-layer guardrail kit, newest first. -->
<!-- ABOUTME: talks-knowledge reads it to measure its key result `talks-ready-again` (#69). -->

# Run log

This talk sends its audience to the kit in
[`guardrails-three-layer/`](../guardrails-three-layer/START_HERE.md). A full run
installs all three layers from the kit's own documents at one commit and checks what
they say a reader will see. An entry's result reads open until every part has run,
and only then clean or failed. The clusters are throwaway ones made with kind.

## 2026-12-28: all three layers

- **Event:** none booked. The events registry lists three deliveries of this talk, all in
  2026, and no later one (conference-management, `events/registry.yaml`, at `78b81d9`,
  read 2026-12-28).
- **Commit:** `dd6c6e012140e3f201f6722b63ccc2a835cc7870`, the tip of `staging` that day. It
  contains the kit's Layer 1 and 3 changes (#65), the Kyverno policies (#66), the Falco rules
  (#67) and the Layer 2 documentation (#68).
- **Result:** open. Layers 1 and 3 passed, and so did all of Layer 2 that this machine can run.
  The Falco `kubeadm reset` rule has not been made to fire in this run. It needs rootful
  Docker, so it runs on GitHub (see "Falco's `kubeadm reset` rule" below).
- **Versions:** the five in bold are the ones the kit's Layer 2 README names.

  | Part | Version |
  |---|---|
  | Kubernetes | **1.37.0** |
  | Kyverno | **1.20.0**, chart **3.10.0** |
  | Falco | **0.45.2**, chart **9.2.2** |
  | kind | 0.33.0 |
  | kubectl | 1.36.2 |
  | Helm | 4.2.1 |
  | Podman, through its `docker` command | 5.4.2 |
  | pre-commit | 4.7.0 |

- **Older on purpose:** Kubernetes. 1.38.0 is out, and no kind release has a node image for
  it (`decisions.md`, 2026-12-28).

### Layers 1 and 3

Passed at 04:50 UTC. Every command in `START_HERE.md`'s two sections, "Layer 1: git hooks +
pre-commit" and "Layer 3: Claude Code hooks", ran in order in a repo made with `git init`.
`pre-commit` and `jq` were on the `PATH`; `gh` and `kubectl` were not. `evaluate.sh` ran before and
after:

```bash
git clone --depth=1 --branch staging https://github.com/peopleforrester/the-day-claude-code-deleted-my-cluster three-layers
three-layers/guardrails-three-layer/bin/evaluate.sh
```

| `bin/evaluate.sh` | Before | After | The guide says |
|---|---|---|---|
| Layer 1 | 2 / 7 | 6 / 7 | 2 / 7, then 6 / 7 |
| Layer 3 | 0 / 6 | 5 / 6 | 0 / 6, then 5 / 6 |

- The two checks still open at the end are the two the guide names: branch protection on
  `main`, and a user-level `~/.claude/settings.json`.
- **Layer 1's verify step** was refused with the text the guide quotes,
  `x BLOCKED: Destructive pattern in bad.sh`, and made no commit.
- **Layer 3's test** was run without a Claude Code session. Its command, `rm -rf /var/lib/etcd`,
  went as a `PreToolUse` event to the two Bash hooks that the installed `settings.json` names,
  and one answered `deny`. The hooks also denied `kubectl delete ns kube-system` and
  `etcd --force-new-cluster`, and let `ls -la` through.

### Layer 2

Passed, 121 of 121 tests, from 04:50 to 04:58 UTC on kind clusters that the tests made and
deleted:

```bash
uv run --group e2e pytest -q -rap e2e/test_kit_layer2_live.py e2e/test_kit_falco_live.py e2e/test_kit_falco_rules.py
```

The first file runs `START_HERE.md`'s install, apply, watch and enforce blocks on an empty
cluster. It runs eight of the README's nine verify steps in each mode, and each showed the text
the README quotes. Falco's kernel probe was off, because it does not load on this machine's
rootless Podman.

| Policy | Audit mode | Enforce mode |
|---|---|---|
| 01, namespaces | Let `kubectl delete ns kube-node-lease` through; the API server's metric counted it | Refused it |
| 02, host paths | Let a pod that mounts `/var/lib/etcd` through; hits showed in reports and events | Refused it |
| 03, pod security | Let a Deployment through that does not rule out privilege escalation; hits showed in reports and events | Refused it |
| 04, exec | Let an exec into the `falco` namespace through; the API server's metric counted it | Refused it |
| 05, cluster-admin bindings | Let a cluster-admin binding for the agent through; hits showed in events | Refused it |

- The enforce step showed `[Deny]` beside all six policy objects in the five files. Each
  policy then let an ordinary request through.
- The privileged pod and the deletion of `kube-system` were refused in both modes, as the README
  says.
- Falco loaded the nine kit rules that the README calls live, the `kubeadm reset` rule among them.

### Falco's `kubeadm reset` rule

Not run yet. The command is `uv run pytest -q e2e_rootful`, which GitHub runs in
`.github/workflows/falco-rootful.yml`. It covers the README's ninth verify step in both modes.
The last pass was at `affbbe1` on 2026-12-26 (run 51992882090), before this run, so it does not
count here.

### Differences from the kit's documents

No verify step that ran gave a different result, so no issue was filed. Two commands were changed:

- The clone took `staging` and a directory of its own. The guide's command takes `main`, which on
  this date is still at `439b45d` and holds none of the changes above.
- Falco's install had `--set 'extra.args={-o,engine.kind=nodriver}'` added, which turns its kernel
  probe off.

**Not part of this run:** the branch protection step, which needs a GitHub repo of its own. Its
suites and their last passes are in `decisions.md` (#91, #93, #94).
