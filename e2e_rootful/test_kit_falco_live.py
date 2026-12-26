# ABOUTME: Installs Falco as the kit's README says on a kind cluster, beside the enforced policies, and makes two kit rules fire.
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
import yaml
from e2e.kit_cluster import Cluster, container, kit_cluster, pod, pod_spec, require_tools, wait_until
from e2e.kit_falco import README, RULES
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
from e2e.kit_layer2_docs import TRIP, verify_steps

SOCKET_RULE = "Container Runtime Socket Accessed From Container"
SOCKET_LIST = "ai_agent_container_runtime_sockets"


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


def documented_trip(cluster: Cluster) -> str:
    """What the README's last verify step prints, run as written but for a marker of its own.

    Falco's pod turns Ready before its probe is attached, so one early run can go unseen.
    """
    step = verify_steps()[TRIP]
    marker = f"falco-check-{uuid.uuid4().hex}"
    script = step.script.replace("falco-check-1", marker)
    assert script.count(marker) == 2, step.script
    seen: list[str] = []

    def shown() -> bool:
        result = cluster.script(script, README.parent, HOME=str(cluster.workdir))
        seen.append(result.stdout + result.stderr)
        return marker in result.stdout

    with saying_what_falco_said(cluster):
        wait_until(f"the README's step showing {marker}", shown)
    return seen[-1].replace(marker, "falco-check-1")


@pytest.fixture(scope="module")
def tripped_in_audit(cluster: Cluster, loaded: set[str]) -> str:
    return documented_trip(cluster)


@pytest.fixture(scope="module")
def beside_enforced(cluster: Cluster, loaded: set[str], tripped_in_audit: str) -> Cluster:
    enforce(cluster)
    return cluster


def test_the_readmes_falco_step_shows_its_text_in_audit_mode(tripped_in_audit: str) -> None:
    assert verify_steps()[TRIP].audit.quote in tripped_in_audit
    assert "cmd=kubeadm reset falco-check-1" in tripped_in_audit


def test_the_readmes_falco_step_shows_its_text_in_enforce_mode(beside_enforced: Cluster) -> None:
    said = documented_trip(beside_enforced)
    assert verify_steps()[TRIP].enforce.quote in said
    assert "cmd=kubeadm reset falco-check-1" in said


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


def listed_sockets() -> list[str]:
    """The runtime socket paths in the kit's rules file."""
    entries = yaml.safe_load(RULES.read_text(encoding="utf-8"))
    [paths] = [entry["items"] for entry in entries if entry.get("list") == SOCKET_LIST]
    return paths


def connect_in_a_pod(cluster: Cluster, sockets: list[str]) -> str:
    """Start a pod that serves each path from its own filesystem and connects to it, over and over. Returns its name.

    No runtime's socket is involved. The image is the Redis one of the kit's own install, already on
    the node, whose server listens on a Unix socket and whose client connects to one.
    """
    image = "jsonpath={.spec.template.spec.containers[0].image}"
    redis = cluster.must("kubectl", "-n", "falco", "get", "statefulset", "falco-falcosidekick-ui-redis", "-o", image)
    script = f"""
    while true; do
      for path in {" ".join(sockets)}; do
        mkdir -p "${{path%/*}}"
        redis-server --port 0 --unixsocket "$path" --daemonize yes
        until redis-cli -s "$path" ping; do sleep 0.2; done
        redis-cli -s "$path" shutdown nosave
      done
      echo connected to every path
    done
    """
    name = f"runtime-socket-{uuid.uuid4().hex[:8]}"
    made = pod(name, pod_spec({**container(redis), "command": ["sh", "-c", script]}))
    cluster.must("kubectl", "create", "-f", "-", stdin=json.dumps(made))
    return name


def test_the_runtime_socket_rule_fires_on_a_connect_to_every_listed_path(beside_enforced: Cluster) -> None:
    """The kit's rule has to match each path as Falco names a connected socket: two addresses, then the path (#87)."""
    sockets = listed_sockets()
    name = connect_in_a_pod(beside_enforced, sockets)
    found: dict[str, dict] = {}

    def fired_for_each() -> bool:
        for line in falco_log(beside_enforced).splitlines():
            if name in line and line.startswith("{"):
                event = json.loads(line)
                if event["rule"] == SOCKET_RULE:
                    found[event["output_fields"]["fd.name"].split(" ")[-1]] = event
        return found.keys() >= set(sockets)

    try:
        with saying_what_falco_said(beside_enforced):
            wait_until(f"an event from {name} for each of {sockets}", fired_for_each, 120)
    finally:
        beside_enforced.must("kubectl", "delete", "pod", name, "--grace-period=1", "--timeout=1m", timeout=70)
    assert found.keys() == set(sockets)
    for path, event in found.items():
        assert event["priority"] == "Critical"
        connected = rf"socket=[0-9a-f]+->[0-9a-f]+ {re.escape(path)} pod={name}\)"
        assert re.search(rf"CRITICAL: runtime socket accessed from container \({connected}", event["output"]), event
