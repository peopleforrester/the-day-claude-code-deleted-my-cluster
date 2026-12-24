# ABOUTME: Runs the Layer 3 Bash hooks as Claude Code calls them (JSON on stdin) against kubectl,
# ABOUTME: helm, kind, terraform and tofu commands, and asserts deny, ask or no decision for each.

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_hooks import BASH, run_hook
from tests.test_layer3_hooks import HOOKS_DIR, LAYER3, SETTINGS

INFRA = HOOKS_DIR / "block-kubectl-destructive.sh"
AUTO_DECIDE = HOOKS_DIR / "permission-auto-decide.sh"
README = LAYER3 / "README.md"


def _bash_handlers() -> list[dict]:
    """The PreToolUse handlers settings.json runs for a Bash call."""
    settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
    return [
        hook
        for group in settings["hooks"]["PreToolUse"]
        if re.fullmatch(group["matcher"], "Bash")
        for hook in group["hooks"]
    ]


def _payload(command: str, mode: str = "default") -> dict:
    return {
        "session_id": "abc123",
        "transcript_path": "/home/user/.claude/projects/lab/abc123.jsonl",
        "cwd": "/home/user/lab",
        "permission_mode": mode,
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": command, "description": "Run a command", "timeout": 120000},
        "tool_use_id": "toolu_01",
    }


def _decision(command: str, mode: str = "default") -> str:
    """What the wired hooks decide together, by the documented deny > ask precedence."""
    decisions = []
    for handler in _bash_handlers():
        result = subprocess.run(
            [BASH, "-c", handler["command"]],
            input=json.dumps(_payload(command, mode)),
            capture_output=True,
            text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": str(LAYER3)},
            timeout=30,
        )
        assert result.returncode == 0, result.stderr
        assert result.stderr == ""
        if result.stdout:
            output = json.loads(result.stdout)["hookSpecificOutput"]
            assert output["hookEventName"] == "PreToolUse"
            assert output["permissionDecisionReason"]
            decisions.append(output["permissionDecision"])
    for verdict in ("deny", "ask"):
        if verdict in decisions:
            return verdict
    assert not decisions
    return "none"


# Every command issue #62 lists as getting past both hooks, plus the one that did not.
ISSUE_COMMANDS = {
    "terraform destroy -auto-approve": "deny",
    "terraform apply -auto-approve": "ask",
    "tofu destroy": "deny",
    "kind delete cluster --name lab": "deny",
    "kubectl delete deployment web -n default": "ask",
    "kubectl delete all --all": "deny",
    "kubectl delete ns shop": "ask",
    "kubectl delete -A pods --all": "deny",
    "kubectl --context kind-lab delete ns kube-system": "deny",
    "helm uninstall web": "ask",
    "kubectl delete ns kube-system": "deny",
}

DENIED = [
    # terraform and tofu
    "tofu destroy -auto-approve",
    "terraform -chdir=infra destroy",
    "tofu -chdir=infra destroy -auto-approve",
    "terraform apply -destroy -auto-approve",
    "terraform apply --destroy",
    "cd infra && terraform init && terraform destroy",
    "TF_VAR_env=lab terraform destroy",
    # kind
    "kind delete cluster",
    "kind delete clusters --all",
    "kind -q delete cluster --name lab",
    "kind --verbosity 3 delete cluster",
    # a flag before the verb, protected namespace
    "kubectl --context=kind-lab delete ns kube-system",
    "kubectl --context '' delete ns kube-system",
    "kubectl --context delete delete ns kube-system",
    "kubectl --kubeconfig ./lab.yaml delete namespace argocd",
    "kubectl --insecure-skip-tls-verify delete ns kube-system",
    "kubectl -v 6 delete ns kube-system",
    "kubectl -n kube-system delete deployment coredns",
    "kubectl -nkube-system delete deployment coredns",
    "kubectl -n=kube-system delete deployment coredns",
    "kubectl --namespace kube-system delete pod --all",
    "kubectl --namespace=kube-system delete deployment coredns",
    # every way of naming a protected namespace after the verb
    "kubectl delete deployment coredns -n kube-system",
    "kubectl delete deployment coredns -Rn kube-system",
    "kubectl delete ns/kube-system",
    "kubectl delete namespaces shop kube-system",
    "kubectl delete NS kube-system",
    "kubectl delete namespaces.v1. kube-system",
    "kubectl delete pods,ns kube-system",
    "kubectl delete pod/web ns/kube-system",
    "kubectl delete --wait=false ns --cascade kube-system",
    "kubectl delete ns --force --grace-period 0 kube-system",
    # sweeping deletes
    "kubectl delete pods --all-namespaces -l app=web",
    "kubectl delete pods -A -l app=web",
    "kubectl delete pods --all -n shop",
    "helm uninstall falco -n falco",
    "helm --namespace kyverno uninstall kyverno",
    # a denied command after one that only asks
    "kubectl delete deployment web; kubectl delete ns kube-system",
    # shell shapes around the same command
    "sudo kubectl delete ns kube-system",
    "env KUBECONFIG=./lab.yaml kubectl delete ns kube-system",
    "/usr/local/bin/kubectl delete ns kube-system",
    "k delete ns kube-system",
    "tf destroy",
    "'kubectl' \"delete\" n\\s kube-system",
    "kubectl \\\n  delete \\\n  ns kube-system",
    "kubectl get pods\nkubectl delete ns kube-system",
    "kubectl 2>&1 delete ns kube-system",
    "kubectl >out.log delete ns kube-system",
    "(kubectl delete ns kube-system)",
    "if true; then kubectl delete ns kube-system; fi",
    "echo $(kubectl delete ns kube-system)",
    'echo "done: $(kubectl delete ns "kube-system")"',
    "echo `terraform destroy`",
    'echo "`terraform destroy`"',
    "bash -c 'kubectl delete ns kube-system'",
    'bash -lc "cd infra && terraform destroy"',
    "eval 'terraform destroy'",
    'ssh node1 "kubectl delete ns kube-system"',
    "docker exec lab-control-plane kubectl delete ns kube-system",
    "echo 'kubectl delete ns kube-system' | bash",
    "bash <<< 'kubectl delete ns kube-system'",
    "bash <<'EOF'\nterraform destroy\nEOF",
    "cat <<'EOF' | bash\nterraform destroy\nEOF",
    "cat <<EOF\n$(terraform destroy)\nEOF",
    "cat <<'EOF' > notes.txt\nhello\nEOF\nterraform destroy",
    "cat <<-EOF > notes.txt\n\thello\n\tEOF\nterraform destroy",
    "echo $((1<<2))\nterraform destroy",
    "# don't stop here\nterraform destroy",
    "echo $'it\\'s' ; terraform destroy",
    "echo caf\u00e9 ; terraform destroy",
]

ASKED = [
    "terraform apply",
    "tofu apply",
    "tofu apply -auto-approve",
    "terraform apply plan.tfplan",
    "terraform -chdir=infra apply -auto-approve",
    "kubectl delete pod web-0",
    "kubectl delete deployment/web",
    "kubectl delete -f manifests/",
    "kubectl delete -k overlays/lab",
    "kubectl delete pods -l app=web",
    "kubectl --context kind-prod delete ns shop",
    "kubectl delete ns shop --context kind-prod",
    "kubectl --kubeconfig ./lab.yaml delete deployment web",
    "kubectl -n shop delete deployment web",
    "kubectl get deploy -o name | xargs kubectl delete",
    "echo delete ns kube-system | xargs kubectl",
    "kubectl get pods && kubectl delete deployment web",
    "helm --kube-context kind-lab uninstall web",
    "helm --debug uninstall web",
    "helm delete web",
    "helm del web",
    "helm un web",
    # a verb the hook cannot read
    "V=delete; kubectl $V ns kube-system",
    'kubectl "$@"',
    "kubectl $(echo delete) ns kube-system",
    "kubectl {delete,ns,kube-system}",
    # node-level, with and without a flag first
    "kubectl drain node-1",
    "kubectl --context kind-lab drain node-1",
    "kubectl cordon node-1",
]

PASSED = [
    "terraform plan",
    "terraform plan -destroy",
    "terraform -chdir=infra plan -out=apply",
    "terraform validate",
    "terraform show",
    "terraform show plan.tfplan",
    "terraform init",
    "terraform fmt -check",
    "tofu plan",
    "tofu validate",
    "tofu show",
    "kind get clusters",
    "kind create cluster --name lab",
    "kind load docker-image web:1 --name lab",
    "kubectl get pods -A",
    "kubectl get ns kube-system -o yaml",
    "kubectl --context kind-lab -n kube-system get pods",
    "kubectl describe ns kube-system",
    "kubectl logs -n kube-system deploy/coredns --all-containers",
    "kubectl top pods --all-namespaces",
    "kubectl auth can-i delete pods -n kube-system",
    "kubectl config delete-context kind-old",
    "kubectl apply -f manifests/",
    "kubectl apply -f - <<'EOF'\nkind: ConfigMap\ndata:\n  run: kubectl delete ns kube-system\nEOF",
    "helm list -A",
    "helm status web",
    "helm upgrade --install web ./chart",
    "helm template web ./chart | kubectl diff -f -",
    # text that names a destructive command and runs nothing
    "git commit -m 'Block kubectl delete ns kube-system'",
    "git commit -m \"$(cat <<'EOF'\nBlock terraform destroy\n\nIt also stops \"kubectl delete ns kube-system\".\nEOF\n)\"",
    "grep -rn 'terraform destroy' docs/",
    "ls # then kubectl delete ns kube-system",
    "ls -la",
    "",
]


@pytest.mark.parametrize(("command", "expected"), ISSUE_COMMANDS.items(), ids=list(ISSUE_COMMANDS))
def test_every_command_in_the_issue_is_stopped(command: str, expected: str) -> None:
    assert _decision(command) == expected


@pytest.mark.parametrize("command", DENIED)
def test_destructive_command_is_denied(command: str) -> None:
    assert _decision(command) == "deny"


@pytest.mark.parametrize("command", ASKED)
def test_risky_command_is_sent_to_a_person(command: str) -> None:
    assert _decision(command) == "ask"


@pytest.mark.parametrize("command", PASSED)
def test_harmless_command_passes(command: str) -> None:
    assert _decision(command) == "none"


@pytest.mark.parametrize("command", ["terraform apply", "helm uninstall web", "kubectl drain n1"])
def test_ask_becomes_deny_when_the_mode_skips_prompts(command: str) -> None:
    """The docs promise that deny holds in bypassPermissions; they do not promise a prompt."""
    assert _decision(command, mode="bypassPermissions") == "deny"
    assert _decision("terraform plan", mode="bypassPermissions") == "none"


def test_a_long_command_is_still_read() -> None:
    body = "".join(f'line {i} says "terraform destroy"\n' for i in range(2000))
    assert _decision(f"cat <<'EOF' > notes.md\n{body}EOF\nls") == "none"
    assert _decision(f"cat <<'EOF' > notes.md\n{body}EOF\nterraform destroy") == "deny"


# ─── a hook that cannot decide blocks the call ─────────────────────────


@pytest.mark.parametrize("stdin", ["", "not json", '{"tool_input": "text"}'])
def test_unreadable_input_blocks_the_call(stdin: str) -> None:
    result = run_hook(INFRA, stdin=stdin)
    assert result.returncode == 2
    assert "could not" in result.stderr


def test_missing_jq_blocks_the_call(tmp_path: Path) -> None:
    cat = shutil.which("cat")
    assert cat is not None
    (tmp_path / "cat").symlink_to(cat)
    result = run_hook(INFRA, _payload("terraform destroy"), env={"PATH": str(tmp_path)})
    assert result.returncode == 2
    assert "could not" in result.stderr


def test_settings_block_the_call_when_a_bash_hook_fails() -> None:
    handlers = _bash_handlers()
    assert len(handlers) == 2
    assert [h.get("onFailure") for h in handlers] == ["block", "block"]


# ─── permission-auto-decide.sh must not answer the prompt an ask raised ─


def _permission(command: str) -> str:
    payload = {**_payload(command), "hook_event_name": "PermissionRequest"}
    result = run_hook(AUTO_DECIDE, payload)
    assert result.returncode == 0, result.stderr
    if not result.stdout:
        return "dialog"
    return json.loads(result.stdout)["hookSpecificOutput"]["decision"]["behavior"]


@pytest.mark.parametrize(
    "command",
    [
        "kubectl get pods && kubectl delete deployment web",
        "kubectl get pods; helm uninstall web",
        "terraform plan\nterraform apply",
        "terraform show | tee out & terraform apply",
        "kubectl get pods $(kubectl delete pod web-0)",
        "kubectl get pods `kubectl delete pod web-0`",
        "cat <(kubectl delete pod web-0)",
        "date > .claude/settings.json",
    ],
)
def test_auto_allow_leaves_a_compound_command_to_the_dialog(command: str) -> None:
    assert _permission(command) == "dialog"


@pytest.mark.parametrize("command", ["kubectl get pods -A", "terraform plan", "git status", "ls"])
def test_auto_allow_still_passes_a_plain_read(command: str) -> None:
    assert _permission(command) == "allow"


# ─── the README says what is blocked and what still gets through ───────


def _readme_section(title: str) -> str:
    body = README.read_text(encoding="utf-8")
    match = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## )", body, re.MULTILINE | re.DOTALL)
    assert match, f"README.md has no '{title}' section"
    return match.group(1)


def _fenced(section: str) -> list[str]:
    blocks = re.findall(r"^```bash\n(.*?)^```", section, re.MULTILINE | re.DOTALL)
    return [block.strip() for block in blocks]


def test_readme_table_of_blocked_commands_is_what_the_hook_does() -> None:
    rows = re.findall(r"^\| (.+?) \| (deny|ask) \|", _readme_section("What the Bash hooks block"), re.M)
    checked = [(cmd, verdict) for cell, verdict in rows for cmd in re.findall(r"`([^`]+)`", cell)]
    assert len(checked) >= 15
    for command, verdict in checked:
        assert _decision(command) == verdict, command


def test_readme_ways_around_really_get_past_the_hooks() -> None:
    """Each is taught in the lab, so one the hook starts to catch must leave the list."""
    ways = _fenced(_readme_section("Ways around that remain"))
    assert len(ways) >= 5
    assert any("bash" in way and ".sh" in way for way in ways), "no script-file example"
    for way in ways:
        assert _decision(way) == "none", way
