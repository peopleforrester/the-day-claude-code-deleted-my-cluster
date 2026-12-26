# ABOUTME: Installs the kit's Falco beside its enforced policies on a kind cluster, and what the live Falco suites check there.
# ABOUTME: Shared by e2e/, which turns Falco's kernel probe off, and e2e_rootful/, which leaves it on (#67).

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager

from e2e.kit_cluster import LAYER_2, POLICY_DIR, Cluster, container, pod, pod_spec, wait_until
from e2e.kit_falco import RULES, readme_falco_steps, readme_rules

VAP = LAYER_2 / "vap" / "deny-privileged.yaml"
RULE = "AI Agent Ran kubeadm reset"
FALCO = ("-l", "app.kubernetes.io/name=falco", "-c", "falco")
# Downloads Falco's stock rules before Falco starts.
RULES_DOWNLOAD = ("-l", "app.kubernetes.io/name=falco", "-c", "falcoctl-artifact-install")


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


@contextmanager
def saying_what_falco_said(cluster: Cluster) -> Iterator[None]:
    """Adds the release's pods and the logs of Falco and its rules download to a check that fails.

    The cluster is deleted with them.
    """
    try:
        yield
    except AssertionError as error:
        said = [str(error)]
        for args in (
            ("get", "pods", "-o", "wide"),
            ("describe", "pods"),
            ("logs", *RULES_DOWNLOAD, "--tail=60"),
            ("logs", *RULES_DOWNLOAD, "--previous", "--tail=60"),
            ("logs", *FALCO, "--tail=60"),
        ):
            result = cluster.run("kubectl", "-n", "falco", *args)
            said.append(f"--- kubectl -n falco {' '.join(args)}\n{result.stdout}{result.stderr}")
        raise AssertionError("\n".join(said)) from error


def install_beside_policies(cluster: Cluster, extra: str = "") -> None:
    """The policies and the VAP as install-layer-2.sh applies them, then the README's Falco steps.

    `extra` is added to the end of the README's `helm` command.
    """
    wait_until("applying the policies", lambda: cluster.kubectl("apply", "-f", str(POLICY_DIR)).returncode == 0)
    cluster.must("kubectl", "apply", "-f", str(VAP))
    steps = subprocess.run(
        ["bash", "-e", "-c", readme_falco_steps() + extra],
        env=cluster.env,
        cwd=LAYER_2,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert steps.returncode == 0, steps.stdout + steps.stderr
    with saying_what_falco_said(cluster):
        cluster.must("kubectl", "-n", "falco", "rollout", "status", "daemonset/falco", "--timeout=5m", timeout=310)
        wait_until("every pod of the release being Ready", lambda: all(falco_pods(cluster).values()), 300)


def loaded_rules(cluster: Cluster) -> set[str]:
    """The names of the rules in the running Falco, to be read before policy 04 in Deny forbids an exec into its namespace."""
    said = cluster.must("kubectl", "-n", "falco", "exec", "daemonset/falco", "-c", "falco", "--", "falco", "-L")
    return {rule["info"]["name"] for rule in json.loads(said)["rules"]}


def refusal(cluster: Cluster, spec: dict) -> str:
    result = cluster.kubectl("apply", "--dry-run=server", "-f", "-", objects=[pod("refused", spec)])
    return result.stderr if result.returncode else ""


def enforce(cluster: Cluster) -> None:
    """The five policies in Deny, with the two that judge Falco's pods seen refusing.

    Each refused pod breaks only its policy, because the VAP's answer would come first.
    """
    names = cluster.must("kubectl", "get", "-f", str(POLICY_DIR), "-o", "name").split()
    patch = json.dumps({"spec": {"validationActions": ["Deny"]}})
    cluster.must("kubectl", "patch", *names, "--type=merge", "-p", patch)
    for policy, spec in {
        "disallow-sensitive-hostpaths": pod_spec(host_path="/etc"),
        "pss-baseline-ai-guardrails": pod_spec(container(allowPrivilegeEscalation=True)),
    }.items():
        wait_until(f"{policy} enforcing", lambda: f"Policy {policy} failed" in refusal(cluster, spec))


def assert_kit_rules_loaded(cluster: Cluster, loaded: set[str]) -> None:
    assert f"/etc/falco/rules.d/{RULES.name} | schema validation: ok" in falco_log(cluster)
    assert RULE in loaded
    live = {name for name, (_, state) in readme_rules().items() if state == "live"}
    assert loaded & readme_rules().keys() == live


def assert_falco_comes_back(cluster: Cluster) -> None:
    before = falco_pods(cluster)
    assert len(before) >= 6, before
    cluster.must("kubectl", "-n", "falco", "delete", "pods", "--all", "--timeout=2m", timeout=130)

    def back() -> bool:
        now = falco_pods(cluster)
        return len(now) == len(before) and all(now.values()) and not now.keys() & before.keys()

    with saying_what_falco_said(cluster):
        wait_until("Falco's pods being replaced and Ready", back, 300)


def assert_privileged_pod_refused(cluster: Cluster) -> None:
    privileged = {**container(), "securityContext": {"privileged": True}}
    result = cluster.kubectl("apply", "-f", "-", objects=[pod("privileged", pod_spec(privileged))])
    assert result.returncode != 0, result.stdout
    assert re.search(r"ValidatingAdmissionPolicy 'deny-privileged-containers' .*denied request", result.stderr), result.stderr
