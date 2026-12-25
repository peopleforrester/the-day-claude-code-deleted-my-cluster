# ABOUTME: Installs Falco as the kit's README says on a kind cluster, beside the enforced policies, and makes a kit rule fire.
# ABOUTME: Needs rootful docker, kind, kubectl, helm and the network; fails, never skips, without them (#67).

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
import uuid
from collections.abc import Callable, Iterator

import pytest
from kit_cluster import LAYER_2, POLICY_DIR, Cluster, container, kit_cluster, pod, pod_spec, require_tools, wait_until
from kit_falco import RULES, helm_env, readme_falco_steps, readme_rules

VAP = LAYER_2 / "vap" / "deny-privileged.yaml"
RULE = "AI Agent Ran kubeadm reset"
FALCO = ("-l", "app.kubernetes.io/name=falco", "-c", "falco")


def require_rootful_docker() -> None:
    """Falco's eBPF probe loads only for the kernel's real root, which a rootless engine's containers never are."""
    info = subprocess.run(
        ["docker", "info", "--format", "{{json .SecurityOptions}}"], capture_output=True, text=True, timeout=60
    )
    assert info.returncode == 0, info.stderr
    if "rootless" in info.stdout:
        pytest.fail("docker is rootless here, and Falco's eBPF probe needs rootful docker: it would exit at startup.")


def falco_pods(cluster: Cluster) -> dict[str, bool]:
    """Every pod of the release, by UID, and whether it is Ready. Pods on their way out are left out."""
    items = json.loads(cluster.must("kubectl", "-n", "falco", "get", "pods", "-o", "json"))["items"]
    return {
        item["metadata"]["uid"]: any(
            condition["type"] == "Ready" and condition["status"] == "True"
            for condition in item["status"].get("conditions", [])
        )
        for item in items
        if "deletionTimestamp" not in item["metadata"]
    }


def falco_log(cluster: Cluster) -> str:
    return cluster.must("kubectl", "-n", "falco", "logs", *FALCO, "--tail=-1")


@pytest.fixture(scope="module")
def cluster() -> Iterator[Cluster]:
    require_tools()
    require_rootful_docker()
    with kit_cluster() as made:
        yield made


@pytest.fixture(scope="module")
def installed(cluster: Cluster) -> Cluster:
    """The policies and the VAP as install-layer-2.sh applies them, then the README's Falco steps."""
    wait_until("applying the policies", lambda: cluster.kubectl("apply", "-f", str(POLICY_DIR)).returncode == 0)
    cluster.must("kubectl", "apply", "-f", str(VAP))
    steps = subprocess.run(
        ["bash", "-e", "-c", readme_falco_steps()],
        env=helm_env(cluster.env, cluster.workdir),
        cwd=LAYER_2,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert steps.returncode == 0, steps.stdout + steps.stderr
    cluster.must("kubectl", "-n", "falco", "rollout", "status", "daemonset/falco", "--timeout=5m", timeout=310)
    wait_until("every pod of the release being Ready", lambda: all(falco_pods(cluster).values()), 300)
    return cluster


@pytest.fixture(scope="module")
def loaded(installed: Cluster) -> set[str]:
    """The names of the rules in the running Falco, read before policy 04 forbids an exec into its namespace."""
    said = installed.must("kubectl", "-n", "falco", "exec", "daemonset/falco", "-c", "falco", "--", "falco", "-L")
    return {rule["info"]["name"] for rule in json.loads(said)["rules"]}


@pytest.fixture(scope="module")
def beside_enforced(installed: Cluster, loaded: set[str]) -> Cluster:
    """The five policies in Deny, with the two that judge Falco's pods seen refusing.

    Each refused pod breaks only its policy, because the VAP's answer would come first.
    """
    names = installed.must("kubectl", "get", "-f", str(POLICY_DIR), "-o", "name").split()
    patch = json.dumps({"spec": {"validationActions": ["Deny"]}})
    installed.must("kubectl", "patch", *names, "--type=merge", "-p", patch)
    for policy, spec in {
        "disallow-sensitive-hostpaths": pod_spec(host_path="/etc"),
        "pss-baseline-ai-guardrails": pod_spec(container(allowPrivilegeEscalation=True)),
    }.items():
        wait_until(f"{policy} enforcing", lambda: f"Policy {policy} failed" in refusal(installed, spec))
    return installed


def refusal(cluster: Cluster, spec: dict) -> str:
    result = cluster.kubectl("apply", "--dry-run=server", "-f", "-", objects=[pod("refused", spec)])
    return result.stderr if result.returncode else ""


def on_the_host(cluster: Cluster, marker: str) -> None:
    """Run a copy of `true` named kubeadm from a scratch directory. The real kubeadm is never involved."""
    directory = cluster.workdir / "not-kubeadm"
    directory.mkdir(exist_ok=True)
    true = shutil.which("true")
    assert true, "no `true` on PATH"
    program = shutil.copy(true, directory / "kubeadm")
    subprocess.run([str(program), "reset", marker], check=True, timeout=30)


def in_a_pod(cluster: Cluster, marker: str) -> None:
    """The same in a pod. Falco's stock rule for a program its image does not hold matches this one too.

    The image is Falco's own, already on the node. Its busybox has no applet called kubeadm, so
    the copy prints that and exits.
    """
    image = "jsonpath={.spec.template.spec.containers[0].image}"
    falco = cluster.must("kubectl", "-n", "falco", "get", "daemonset", "falco", "-o", image)
    script = f"cp /bin/busybox /tmp/kubeadm; /tmp/kubeadm reset {marker}; true"  # tmp-ok: the pod's own filesystem
    spec = pod_spec({**container(falco), "command": ["sh", "-c", script]}, restartPolicy="Never")
    made = pod(f"not-kubeadm-{uuid.uuid4().hex[:8]}", spec)
    cluster.must("kubectl", "create", "-f", "-", stdin=json.dumps(made))


def test_the_running_falco_loaded_the_kits_rules(installed: Cluster, loaded: set[str]) -> None:
    assert f"/etc/falco/rules.d/{RULES.name} | schema validation: ok" in falco_log(installed)
    assert RULE in loaded
    live = {name for name, (_, state) in readme_rules().items() if state == "live"}
    assert loaded & readme_rules().keys() == live


def test_falco_comes_back_beside_the_enforced_policies(beside_enforced: Cluster) -> None:
    before = falco_pods(beside_enforced)
    assert len(before) >= 6, before
    beside_enforced.must("kubectl", "-n", "falco", "delete", "pods", "--all", "--timeout=2m", timeout=130)

    def back() -> bool:
        now = falco_pods(beside_enforced)
        return len(now) == len(before) and all(now.values()) and not now.keys() & before.keys()

    wait_until("Falco's pods being replaced and Ready", back, 300)


def test_a_privileged_pod_in_default_is_still_refused(beside_enforced: Cluster) -> None:
    privileged = {**container(), "securityContext": {"privileged": True}}
    result = beside_enforced.kubectl("apply", "-f", "-", objects=[pod("privileged", pod_spec(privileged))])
    assert result.returncode != 0, result.stdout
    assert re.search(r"ValidatingAdmissionPolicy 'deny-privileged-containers' .*denied request", result.stderr), result.stderr


@pytest.mark.parametrize("run_kubeadm", [on_the_host, in_a_pod])
def test_the_kubeadm_reset_rule_fires(beside_enforced: Cluster, run_kubeadm: Callable[[Cluster, str], None]) -> None:
    """Falco on kind sees every process on the machine, so the event has to carry this run's marker."""
    marker = f"kit-test-{uuid.uuid4().hex}"

    def events() -> list[dict]:
        lines = [line for line in falco_log(beside_enforced).splitlines() if marker in line and line.startswith("{")]
        return [event for event in map(json.loads, lines) if event["rule"] == RULE]

    def fired() -> bool:
        # Falco's pod turns Ready before its probe is attached, so one early run can go unseen.
        run_kubeadm(beside_enforced, marker)
        time.sleep(3)
        return bool(events())

    wait_until(f"an event for {marker}", fired)
    event = events()[0]
    assert event["priority"] == "Emergency"
    assert "EMERGENCY: kubeadm reset executed (user=" in event["output"]
    assert f"cmd=kubeadm reset {marker}" in event["output"]
