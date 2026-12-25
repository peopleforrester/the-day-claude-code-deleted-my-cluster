# ABOUTME: Installs Falco as the kit's README says on a kind cluster, beside the enforced policies, and makes a kit rule fire.
# ABOUTME: Needs rootful docker, kind, kubectl, helm and the network; fails, never skips, without them (#67).

from __future__ import annotations

import json
import shutil
import subprocess
import time
import uuid
from collections.abc import Callable, Iterator

import pytest
from e2e.kit_cluster import Cluster, container, kit_cluster, pod, pod_spec, require_tools, wait_until
from e2e.kit_falco_cluster import (
    RULE,
    assert_falco_comes_back,
    assert_kit_rules_loaded,
    assert_privileged_pod_refused,
    enforce,
    falco_log,
    install_beside_policies,
    loaded_rules,
    saying_what_falco_said,
)


def require_rootful_docker() -> None:
    """Falco's eBPF probe loads only for the kernel's real root, which a rootless engine's containers never are."""
    info = subprocess.run(
        ["docker", "info", "--format", "{{json .SecurityOptions}}"], capture_output=True, text=True, timeout=60
    )
    assert info.returncode == 0, info.stderr
    if "rootless" in info.stdout:
        pytest.fail("docker is rootless here, and Falco's eBPF probe needs rootful docker: it would exit at startup.")


@pytest.fixture(scope="module")
def cluster() -> Iterator[Cluster]:
    require_tools()
    require_rootful_docker()
    with kit_cluster() as made:
        yield made


@pytest.fixture(scope="module")
def loaded(cluster: Cluster) -> set[str]:
    install_beside_policies(cluster)
    return loaded_rules(cluster)


@pytest.fixture(scope="module")
def beside_enforced(cluster: Cluster, loaded: set[str]) -> Cluster:
    enforce(cluster)
    return cluster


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


def test_the_running_falco_loaded_the_kits_rules(cluster: Cluster, loaded: set[str]) -> None:
    assert_kit_rules_loaded(cluster, loaded)


def test_falco_comes_back_beside_the_enforced_policies(beside_enforced: Cluster) -> None:
    assert_falco_comes_back(beside_enforced)


def test_a_privileged_pod_in_default_is_still_refused(beside_enforced: Cluster) -> None:
    assert_privileged_pod_refused(beside_enforced)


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

    with saying_what_falco_said(beside_enforced):
        wait_until(f"an event for {marker}", fired)
    event = events()[0]
    assert event["priority"] == "Emergency"
    assert "EMERGENCY: kubeadm reset executed (user=" in event["output"]
    assert f"cmd=kubeadm reset {marker}" in event["output"]
