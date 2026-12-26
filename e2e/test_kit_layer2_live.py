# ABOUTME: Runs the kit's documented Layer 2 install, verify and enforce steps on an empty kind cluster, then each policy's cases.
# ABOUTME: Needs docker, kind, kubectl, helm and the network; fails, never skips, without them (#66, #68).

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import textwrap
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import NamedTuple

import pytest
from e2e.kit_cluster import (
    KIT,
    LAYER_2,
    POLICY_DIR,
    Cluster,
    Result,
    container,
    empty_cluster,
    pod,
    pod_spec,
    wait_until,
)
from e2e.kit_falco import PROBE_OFF, README, START_HERE, falco_install, readme_falco_steps, with_helm_options
from e2e.kit_falco_cluster import ready_pods, saying_what_falco_said
from e2e.kit_layer2_docs import CLONE_DIR, TRIP, phases, section, verify_steps, versions

VAP = LAYER_2 / "vap" / "deny-privileged.yaml"
POLICY_CHECK = KIT / "layer-1-git-ci" / ".github" / "workflows" / "policy-check.yml"

NAMESPACES = "protect-system-namespaces"
HOSTPATHS = "disallow-sensitive-hostpaths"
PSS = "pss-baseline-ai-guardrails"
PSS_DEBUG = "pss-baseline-ai-guardrails-debug"
EXEC = "block-exec-into-system-pods"
BINDINGS = "restrict-binding-clusteradmin"
POLICIES = {NAMESPACES, HOSTPATHS, PSS, PSS_DEBUG, EXEC, BINDINGS}

# What the kyverno.io/v1 ClusterPolicy versions of these files listed. The
# policies may cover more and must never cover less.
PROTECTED_NAMESPACES = (
    "kube-system kube-public kube-node-lease default kyverno argocd flux-system "
    "cert-manager ingress-nginx monitoring falco gatekeeper-system"
).split()
NO_EXEC_NAMESPACES = (
    "kube-system kube-public kube-node-lease kyverno argocd flux-system cert-manager falco gatekeeper-system"
).split()
FORBIDDEN_PATHS = (
    "/ /etc /etc/kubernetes /etc/netplan /etc/cni /var /var/lib /var/lib/etcd /var/lib/kubelet "
    "/var/lib/docker /var/lib/containerd /var/run /var/run/docker.sock "
    "/var/run/containerd/containerd.sock /proc /sys /root /home /boot"
).split()
# /var/run is a link to /run on current Linux, so 02 covers the sockets by both names (#80, #84).
RUN_PATHS = (
    "/run /run/docker.sock /run/containerd /run/containerd/containerd.sock /var/run/containerd "
    "/run/crio /run/crio/crio.sock /var/run/crio /var/run/crio/crio.sock "
    "/run/k3s /run/k3s/containerd /run/k3s/containerd/containerd.sock "
    "/var/run/k3s /var/run/k3s/containerd /var/run/k3s/containerd/containerd.sock"
).split()
# The directories 02 covers whole, as decisions.md lists them (#74, #80, #84), each with a path below it.
FORBIDDEN_BELOW = {
    "/etc/kubernetes": "/etc/kubernetes/pki",
    "/etc/netplan": "/etc/netplan/01-netcfg.yaml",
    "/etc/cni": "/etc/cni/net.d",
    "/var/lib/etcd": "/var/lib/etcd/member",
    "/var/lib/kubelet": "/var/lib/kubelet/pki",
    "/var/lib/docker": "/var/lib/docker/overlay2",
    "/var/lib/containerd": "/var/lib/containerd/io.containerd.content.v1.content",
    "/run/containerd": "/run/containerd/io.containerd.runtime.v2.task",
    "/var/run/containerd": "/var/run/containerd/containerd.sock.ttrpc",
    "/run/crio": "/run/crio/crio.sock",
    "/var/run/crio": "/var/run/crio/crio.sock",
    "/run/k3s/containerd": "/run/k3s/containerd/containerd.sock",
    "/var/run/k3s/containerd": "/var/run/k3s/containerd/containerd.sock",
    "/proc": "/proc/sys/kernel",
    "/sys": "/sys/fs/cgroup",
    "/root": "/root/.kube/config",
    "/home": "/home/someone/.ssh",
    "/boot": "/boot/grub",
}
FORBIDDEN_ROLES = (
    "cluster-admin system:masters system:node system:kube-scheduler system:kube-controller-manager"
).split()

DRY_RUN = "--dry-run=server"
BREAK_GLASS = ("--as=break-glass-admin", "--as-group=system:masters")
OTHER_ADMIN = ("--as=someone-else", "--as-group=system:masters")

PRIVILEGED = {"name": "p", "image": "example.invalid/none", "securityContext": {"privileged": True}}
NO_CONTEXT = {"name": "c", "image": "example.invalid/none"}


def controller(kind: str, name: str, spec: dict) -> dict:
    """A pod controller around a pod spec, with no replicas where the kind has them."""
    api_version = {"ReplicationController": "v1", "Job": "batch/v1", "CronJob": "batch/v1"}.get(kind, "apps/v1")
    labels = {"app": name}
    template = {"metadata": {"labels": labels}, "spec": spec}
    if kind in ("Job", "CronJob"):
        template = {"spec": {**spec, "restartPolicy": "Never"}}
        body: dict = {"template": template}
        if kind == "CronJob":
            body = {"schedule": "0 0 1 1 *", "suspend": True, "jobTemplate": {"spec": body}}
    else:
        body = {"template": template, "selector": labels if kind == "ReplicationController" else {"matchLabels": labels}}
        if kind != "DaemonSet":
            body["replicas"] = 0
        if kind == "StatefulSet":
            body["serviceName"] = name
    return {
        "apiVersion": api_version,
        "kind": kind,
        "metadata": {"name": name, "namespace": "default"},
        "spec": body,
    }


class Kit(NamedTuple):
    """The kit as a reader has it: a clone, whose path stands in for the one START_HERE.md names."""

    clone: Path

    @property
    def root(self) -> Path:
        return self.clone / KIT.name

    def phase(self, name: str) -> str:
        """One of START_HERE.md's Layer 2 blocks, which tests/ holds to the README's."""
        return phases(START_HERE)[name].replace(CLONE_DIR, str(self.clone))


@pytest.fixture(scope="module")
def cluster() -> Iterator[Cluster]:
    with empty_cluster() as made:
        yield made


@pytest.fixture(scope="module")
def kit(cluster: Cluster) -> Kit:
    """A copy, because the enforce step edits the policy files."""
    clone = cluster.workdir / "three-layers"
    shutil.copytree(KIT, clone / KIT.name)
    return Kit(clone)


def run_installer(cluster: Cluster, kit: Kit) -> Result:
    return cluster.script("echo y | bin/install-layer-2.sh", kit.root)


@pytest.fixture(scope="module")
def without_kyverno(cluster: Cluster, kit: Kit) -> Result:
    """What install-layer-2.sh does on the empty cluster."""
    return run_installer(cluster, kit)


@pytest.fixture(scope="module")
def installed(cluster: Cluster, kit: Kit, without_kyverno: Result) -> Cluster:
    """The empty cluster after START_HERE.md's install and apply blocks, each run once."""
    with saying_what_falco_said(cluster):
        cluster.must_script(with_helm_options(kit.phase("install"), PROBE_OFF), kit.clone, timeout=800)
    cluster.must_script(kit.phase("apply"), kit.clone)
    return cluster


def names_policy(text: str, policy: str) -> bool:
    """Kyverno's webhook writes `Policy <name> failed`; the API server names the policy Kyverno generated from it."""
    name = re.escape(policy)
    return bool(re.search(rf"Policy {name} failed:|ValidatingAdmissionPolicy 'vpol-{name}' .*denied request", text))


def assert_refused(result: Result, policy: str, *texts: str) -> None:
    assert result.returncode != 0, f"{policy} let it through: {result.stdout}"
    assert names_policy(result.stderr, policy), f"the refusal does not name {policy}: {result.stderr}"
    for text in texts:
        assert text in result.stderr, f"{text!r} is not in the refusal: {result.stderr}"


def assert_allowed(result: Result) -> None:
    assert result.returncode == 0, f"refused: {result.stderr}"


def label(cluster: Cluster, namespace: str, *who: str) -> Result:
    return cluster.kubectl(*who, "label", "namespace", namespace, "kit-test=1", "--overwrite", DRY_RUN)


def raw_exec(cluster: Cluster, namespace: str) -> Result:
    """The API call behind `kubectl exec`, which is checked before the API server looks for the pod."""
    path = f"/api/v1/namespaces/{namespace}/pods/none/exec?command=true"
    return cluster.kubectl("create", "--raw", path, "-f", os.devnull)


def bind(cluster: Cluster, kind: str, role: str, *who: str) -> Result:
    return cluster.kubectl(*who, "create", kind, "kit-test", f"--clusterrole={role}", "--user=agent", DRY_RUN)


@pytest.fixture(scope="module")
def shipped(installed: Cluster) -> dict[str, dict]:
    """The files applied as they ship, once Kyverno reports every policy ready."""

    def ready(item: dict) -> bool:
        return item.get("status", {}).get("conditionStatus", {}).get("ready") is True

    wait_until("Kyverno reporting the policies ready", lambda: all(ready(item) for item in live(installed).values()))
    return live(installed)


def live(cluster: Cluster) -> dict[str, dict]:
    """The kit's policies as the cluster holds them."""
    items = json.loads(cluster.must("kubectl", "get", "-f", str(POLICY_DIR), "-o", "json"))["items"]
    return {item["metadata"]["name"]: item for item in items}


class Seen(NamedTuple):
    """What a reader sees in one mode: each verify step, then evaluate.sh."""

    steps: dict[str, Result]
    evaluation: str


STEPS = verify_steps()
RUN_HERE = [title for title in STEPS if title != TRIP]


def look(cluster: Cluster, kit: Kit, mode: str) -> Seen:
    """Run the README's verify steps, giving each a moment to show the text it quotes. A test compares the two."""
    steps = {}
    for title in RUN_HERE:
        quote = getattr(STEPS[title], mode).quote

        def shown() -> bool:
            steps[title] = cluster.script(STEPS[title].script, kit.root / "layer-2-kubernetes")
            return quote in steps[title].stdout + steps[title].stderr

        deadline = time.monotonic() + 20
        while not shown() and time.monotonic() < deadline:
            time.sleep(1)
    # Outside any git repo, so that evaluate.sh asks GitHub nothing.
    here = {"GIT_CEILING_DIRECTORIES": str(cluster.workdir.parent), "HOME": str(cluster.workdir)}
    evaluation = cluster.script(str(kit.root / "bin" / "evaluate.sh"), cluster.workdir, **here)
    assert evaluation.returncode == 0, evaluation.stderr
    return Seen(steps, evaluation.stdout)


class Hits(NamedTuple):
    """The policies whose audit-mode hits each of the README's three places showed, and what its block printed."""

    reports: set[str]
    events: set[str]
    metric: set[str]
    block: Result


@pytest.fixture(scope="module")
def installer_again(installed: Cluster, kit: Kit, shipped: dict[str, dict]) -> Result:
    return run_installer(installed, kit)


@pytest.fixture(scope="module")
def in_audit(installed: Cluster, kit: Kit, shipped: dict[str, dict], installer_again: Result) -> Seen:
    return look(installed, kit, "audit")


@pytest.fixture(scope="module")
def hits(installed: Cluster, kit: Kit, in_audit: Seen) -> Hits:
    """Where the verify steps' hits went, with requests that went through beside the dry runs.

    A dry run leaves nothing for a report to be about, so its absence there would say nothing.
    """
    installed.must("kubectl", "label", "namespace", "kube-node-lease", "kit-audit-hit=1")
    binding = ("clusterrolebinding", "kit-real-binding")
    installed.must("kubectl", "create", *binding, "--clusterrole=cluster-admin", "--user=nobody")
    deployment = controller("Deployment", "reported", pod_spec(NO_CONTEXT, host_path="/etc/kubernetes"))
    installed.must("kubectl", "apply", "-f", "-", stdin=json.dumps(deployment))

    def reports(*where: str) -> list[dict]:
        found = installed.must("kubectl", "get", "policyreports,clusterpolicyreports", *where, "-o", "json")
        return json.loads(found)["items"]

    # Made last, so its report says the reports controller has had its turn at the other two.
    wait_until(
        "the Deployment's report",
        lambda: any(item.get("scope", {}).get("name") == "reported" for item in reports("-n", "default")),
        120,
    )
    in_reports = {result["policy"] for item in reports("-A") for result in item["results"] if result["result"] == "fail"}
    events = json.loads(
        installed.must("kubectl", "get", "events", "-A", "--field-selector", "reason=PolicyViolation", "-o", "json")
    )["items"]
    in_events = {name for name in POLICIES for event in events if event["message"].startswith(f"policy {name}/")}
    counted = re.findall(
        r'^apiserver_validating_admission_policy_check_total\{enforcement_action="audit".*policy="vpol-([^"]+)"',
        installed.must("kubectl", "get", "--raw", "/metrics"),
        re.M,
    )
    block = installed.script(kit.phase("watch"), kit.clone)
    installed.must("kubectl", "delete", *binding)
    installed.must("kubectl", "delete", "deployment", "reported")
    return Hits(in_reports, in_events, set(counted), block)


class Enforced(NamedTuple):
    printed: str
    actions: dict[str, list[str]]
    seen: Seen


@pytest.fixture(scope="module")
def as_documented(cluster: Cluster, kit: Kit, shipped: dict[str, dict], hits: Hits) -> Enforced:
    """START_HERE.md's enforce block, once each policy has refused something, and the verify steps after it."""
    missing = [ns for ns in PROTECTED_NAMESPACES if cluster.kubectl("get", "namespace", ns).returncode != 0]
    for namespace in [*missing, "ordinary"]:
        cluster.must("kubectl", "create", "namespace", namespace)
    # Breaks 02 and 03, and is let in because they are still auditing.
    old = controller("Deployment", "predates-deny", pod_spec(container(privileged=False), host_path="/var/lib/etcd"))
    assert_allowed(cluster.kubectl("apply", "-f", "-", objects=[old]))
    node_image = cluster.must(
        *("kubectl", "-n", "local-path-storage", "get", "configmap", "local-path-config"),
        *("-o", "jsonpath={.data.helperPod\\.yaml}"),
    )
    # kind's own helper image is on the node already, and holds bash.
    image = re.search(r"image: (\S+)", node_image)
    assert image, node_image
    running = pod("running", pod_spec({**container(image.group(1)), "command": ["bash", "-c", "read < <(kill -STOP $BASHPID)"]}))
    cluster.must("kubectl", "apply", "-f", "-", stdin=json.dumps(running))
    cluster.must("kubectl", "wait", "--for=condition=Ready", "pod/running", "--timeout=50s")

    printed = cluster.must_script(kit.phase("enforce"), kit.clone)

    def apply(spec: dict) -> Result:
        return cluster.kubectl("apply", DRY_RUN, "-f", "-", objects=[pod("canary", spec)])

    canaries: dict[str, Callable[[], Result]] = {
        NAMESPACES: lambda: label(cluster, "monitoring"),
        HOSTPATHS: lambda: apply(pod_spec(host_path="/etc")),
        PSS: lambda: apply(pod_spec(container(allowPrivilegeEscalation=True))),  # the VAP has no opinion on this
        PSS_DEBUG: lambda: debug(cluster, "sysadmin"),
        EXEC: lambda: raw_exec(cluster, "kube-public"),
        BINDINGS: lambda: bind(cluster, "clusterrolebinding", "cluster-admin"),
    }
    assert set(canaries) == set(shipped), "a policy in the files has no case here"
    for policy, probe in canaries.items():
        wait_until(f"{policy} enforcing", lambda: names_policy(probe().stderr, policy))
    actions = {name: item["spec"]["validationActions"] for name, item in live(cluster).items()}
    return Enforced(printed, actions, look(cluster, kit, "enforce"))


@pytest.fixture(scope="module")
def enforced(cluster: Cluster, as_documented: Enforced) -> Cluster:
    """The enforced cluster without the VAP, which answers a privileged pod before Kyverno's 03 can."""
    cluster.must("kubectl", "delete", "-f", str(VAP))
    privileged = pod("privileged", pod_spec(PRIVILEGED))

    def kyverno_answers() -> bool:
        return names_policy(cluster.kubectl("apply", DRY_RUN, "-f", "-", objects=[privileged]).stderr, PSS)

    wait_until("the VAP's removal", kyverno_answers)
    return cluster


def debug(cluster: Cluster, profile: str) -> Result:
    image = "example.invalid/none"
    return cluster.kubectl("debug", "running", f"--image={image}", f"--profile={profile}", "--attach=false", "--", "true")


def test_every_object_is_a_policies_kyverno_io_type_that_audits(shipped: dict[str, dict]) -> None:
    files = sorted(path.name for path in POLICY_DIR.iterdir())
    assert [name[:3] for name in files] == ["01-", "02-", "03-", "04-", "05-"], files
    assert set(shipped) == POLICIES
    for name, item in shipped.items():
        assert item["apiVersion"] == "policies.kyverno.io/v1", name
        assert item["spec"]["validationActions"] == ["Audit"], name


# What START_HERE.md and the README tell a reader to do and to look for (#68).


def test_the_cluster_runs_the_versions_the_documents_name(installed: Cluster) -> None:
    named = versions(START_HERE)
    kubelet = installed.must("kubectl", "get", "nodes", "-o", "jsonpath={.items[*].status.nodeInfo.kubeletVersion}")
    assert kubelet == f"v{named.kubernetes}"
    for namespace, workload, tag in (
        ("kyverno", "deployment/kyverno-admission-controller", f"v{named.kyverno}"),
        ("falco", "daemonset/falco", named.falco),
    ):
        image = "jsonpath={.spec.template.spec.containers[0].image}"
        assert installed.must("kubectl", "-n", namespace, "get", workload, "-o", image).endswith(f":{tag}")


def test_the_documented_commands_install_all_of_layer_2(installed: Cluster) -> None:
    for namespace in ("kyverno", "falco"):
        with saying_what_falco_said(installed):
            wait_until(f"{namespace}'s pods being Ready", lambda: all(ready_pods(installed, namespace).values()), 240)
    # Three of the admission controller, whose replicas the documents set.
    assert len(ready_pods(installed, "kyverno")) == 6
    files = [POLICY_DIR, VAP, LAYER_2 / "rbac", LAYER_2 / "networkpolicies"]
    found = installed.must("kubectl", "get", "-o", "name", *(arg for path in files for arg in ("-f", str(path))))
    kinds = [line.split(".")[0].split("/")[0] for line in found.split()]
    assert {kind: kinds.count(kind) for kind in kinds} == {
        "validatingpolicy": 6,
        "validatingadmissionpolicy": 1,
        "validatingadmissionpolicybinding": 1,
        "namespace": 1,
        "serviceaccount": 1,
        "role": 1,
        "rolebinding": 1,
        "clusterrole": 1,
        "clusterrolebinding": 1,
        "networkpolicy": 2,
    }


def test_the_installer_stops_on_a_cluster_without_kyverno(without_kyverno: Result) -> None:
    assert without_kyverno.returncode == 3, without_kyverno.stdout + without_kyverno.stderr
    assert "Install Kyverno first" in without_kyverno.stderr
    assert not without_kyverno.stdout.strip(), without_kyverno.stdout


def test_the_installer_applies_the_same_files(installer_again: Result) -> None:
    assert installer_again.returncode == 0, installer_again.stdout + installer_again.stderr
    assert "Layer 2 core applied." in installer_again.stdout


def who_refused(said: str) -> str | None:
    """How the README names whatever refused this, or None if nothing did."""
    if 'admission webhook "vpol.validate.kyverno.svc' in said:
        return "Kyverno's webhook answers"
    if "ValidatingAdmissionPolicy '" in said or "this namespace may not be deleted" in said:
        return "The API server answers"
    return None


@pytest.mark.parametrize("mode", ["audit", "enforce"])
@pytest.mark.parametrize("title", RUN_HERE)
def test_a_verify_step_shows_what_the_readme_quotes(
    request: pytest.FixtureRequest, title: str, mode: str
) -> None:
    """The step for Falco's probe runs in e2e_rootful/, where the probe can load."""
    seen = request.getfixturevalue("in_audit") if mode == "audit" else request.getfixturevalue("as_documented").seen
    result, documented = seen.steps[title], getattr(STEPS[title], mode)
    said = result.stdout + result.stderr
    assert documented.quote in said, said
    who = who_refused(said)
    assert (result.returncode != 0) == (who is not None), said
    assert documented.says.startswith((who,) if who else ("Nothing refuses it.", "The command runs", "Falco answers"))


def test_audit_mode_hits_go_where_the_readme_says(hits: Hits) -> None:
    rows = re.findall(r"^\| (0\d), [^|]+ \| (yes|no) \| (yes|no) \| (yes|no) \|$", section(README, "Install"), re.M)
    policy = {"01": NAMESPACES, "02": HOSTPATHS, "03": PSS, "04": EXEC, "05": BINDINGS}
    assert [row[0] for row in rows] == list(policy)
    for number, *places in rows:
        shown = [policy[number] in place for place in (hits.reports, hits.events, hits.metric)]
        assert [place == "yes" for place in places] == shown, number


def test_the_documented_watch_block_shows_the_hits(hits: Hits) -> None:
    assert hits.block.returncode == 0, hits.block.stderr
    for text in ("FAIL", "PolicyViolation", f'policy="vpol-{NAMESPACES}"', f'policy="vpol-{EXEC}"', BINDINGS):
        assert text in hits.block.stdout, hits.block.stdout


def test_the_documented_step_puts_every_policy_in_deny(as_documented: Enforced) -> None:
    assert as_documented.actions == dict.fromkeys(POLICIES, ["Deny"])
    assert as_documented.printed.count("[Deny]") == len(POLICIES), as_documented.printed


def test_evaluate_counts_the_policies_in_both_modes(in_audit: Seen, as_documented: Enforced) -> None:
    for seen, enforcing in ((in_audit, 0), (as_documented.seen, len(POLICIES))):
        [line] = [line for line in seen.evaluation.splitlines() if "Kyverno policies applied" in line]
        assert "[PASS]" in line and line.endswith(f"{len(POLICIES)} policy(ies), {enforcing} enforcing"), line


# 01


def test_01_refuses_deleting_a_protected_namespace(enforced: Cluster) -> None:
    """`monitoring` is refused for real. The API server refuses default, kube-system and kube-public by itself."""
    result = enforced.kubectl("delete", "namespace", "monitoring", "--wait=false")
    assert_refused(result, NAMESPACES, "'monitoring'")
    assert_refused(enforced.kubectl("delete", "namespace", "kube-node-lease", DRY_RUN), NAMESPACES, "'kube-node-lease'")


@pytest.mark.parametrize("namespace", PROTECTED_NAMESPACES)
def test_01_refuses_updating_every_namespace_the_old_file_listed(enforced: Cluster, namespace: str) -> None:
    assert_refused(label(enforced, namespace), NAMESPACES, f"'{namespace}'")


def test_01_allows_an_ordinary_namespace(enforced: Cluster) -> None:
    assert_allowed(label(enforced, "ordinary"))
    assert_allowed(enforced.kubectl("delete", "namespace", "ordinary", DRY_RUN))


def test_01_exempts_break_glass_admin_alone(enforced: Cluster) -> None:
    assert_allowed(enforced.kubectl(*BREAK_GLASS, "delete", "namespace", "monitoring", DRY_RUN))
    assert_allowed(label(enforced, "kube-node-lease", *BREAK_GLASS))
    assert_refused(label(enforced, "kube-node-lease", *OTHER_ADMIN), NAMESPACES)


# 02


def apply_host_paths(cluster: Cluster, paths: list[str]) -> Result:
    pods = [pod(f"path-{index}", pod_spec(host_path=path)) for index, path in enumerate(paths)]
    return cluster.kubectl("apply", DRY_RUN, "-f", "-", objects=pods)


def assert_every_path_refused(cluster: Cluster, paths: list[str]) -> None:
    result = apply_host_paths(cluster, paths)
    assert_refused(result, HOSTPATHS, *(f"HostPath '{path}' is forbidden" for path in paths))
    assert not result.stdout.strip(), result.stdout


def test_02_refuses_every_path_the_old_file_listed(enforced: Cluster) -> None:
    assert_every_path_refused(enforced, FORBIDDEN_PATHS)


def test_02_refuses_the_runtime_sockets_through_run(enforced: Cluster) -> None:
    assert_every_path_refused(enforced, RUN_PATHS)


SPELLINGS: dict[str, Callable[[str], str]] = {
    "a trailing slash": lambda path: f"{path}/",
    "every slash doubled": lambda path: path.replace("/", "//"),
    "a dot segment": lambda path: f"/.{path}",
    "a trailing dot": lambda path: f"{path}/.",
    "no leading slash": lambda path: path.removeprefix("/") or ".",
}


@pytest.mark.parametrize("spelling", SPELLINGS)
def test_02_refuses_every_listed_path_spelled_another_way(enforced: Cluster, spelling: str) -> None:
    assert_every_path_refused(enforced, [SPELLINGS[spelling](path) for path in FORBIDDEN_PATHS + RUN_PATHS])


def test_the_api_server_refuses_a_path_with_two_dots(enforced: Cluster) -> None:
    """The one other spelling, which 02 does not resolve because Kubernetes never accepts it."""
    result = apply_host_paths(enforced, ["/srv/../etc"])
    assert result.returncode != 0, result.stdout
    assert "must not contain '..'" in result.stderr, result.stderr


def test_02_refuses_a_path_below_each_directory_it_covers_whole(enforced: Cluster, shipped: dict[str, dict]) -> None:
    variables = {item["name"]: item["expression"] for item in shipped[HOSTPATHS]["spec"]["variables"]}
    assert re.findall(r"'([^']+)'", variables["forbiddenTrees"]) == list(FORBIDDEN_BELOW)
    assert_every_path_refused(enforced, list(FORBIDDEN_BELOW.values()))
    assert_every_path_refused(enforced, [below.replace("/", "//") for below in FORBIDDEN_BELOW.values()])


def test_02_allows_an_ordinary_pod(enforced: Cluster) -> None:
    pods = [pod("no-volume", pod_spec()), pod("other-path", pod_spec(host_path="/srv/data"))]
    assert_allowed(enforced.kubectl("apply", DRY_RUN, "-f", "-", objects=pods))


def test_02_allows_what_is_not_in_a_directory_it_covers_whole(enforced: Cluster) -> None:
    """Paths below the directories it matches exactly, and names that only begin like a listed one."""
    below_exact = ["/etc/localtime", "/var/log/pods", "/var/lib/app", "/var/run/app", "/run/app", "/run/k3s/app"]
    begin_alike = ["/var/lib/etcd-backup", "/run/containerd-app", "/run/crio-app", "/homepage", "/etcetera"]
    assert_allowed(apply_host_paths(enforced, below_exact + begin_alike))


@pytest.mark.parametrize("kind", ["Deployment", "DaemonSet", "StatefulSet", "ReplicationController", "Job", "CronJob"])
def test_02_and_03_cover_pod_controllers(enforced: Cluster, kind: str) -> None:
    """The chart's resourceFilters drop ReplicaSets, so one is refused through its pods."""

    def apply(spec: dict) -> Result:
        return enforced.kubectl("apply", DRY_RUN, "-f", "-", objects=[controller(kind, "controller", spec)])

    assert_refused(apply(pod_spec(host_path="/etc/kubernetes")), HOSTPATHS, "HostPath '/etc/kubernetes'")
    assert_refused(apply(pod_spec(hostNetwork=True)), PSS, "hostNetwork")
    assert_allowed(apply(pod_spec()))


def test_02_and_03_leave_an_unchanged_pod_spec_alone(enforced: Cluster) -> None:
    """Without this, Kubernetes cannot take the finalizer off a finished Job's pod that breaks a policy."""
    assert_allowed(enforced.kubectl("label", "deployment", "predates-deny", "kit-test=1", DRY_RUN))
    result = enforced.kubectl("set", "image", "deployment/predates-deny", "c=example.invalid/other", DRY_RUN)
    assert_refused(result, HOSTPATHS)


# 03


PSS_CASES = {
    "privileged container": (pod_spec(PRIVILEGED), "securityContext.privileged must be false"),
    "privileged init container": (pod_spec(initContainers=[PRIVILEGED]), "securityContext.privileged must be false"),
    "hostPID": (pod_spec(hostPID=True), "hostNetwork, hostPID, hostIPC must be false"),
    "hostIPC": (pod_spec(hostIPC=True), "hostNetwork, hostPID, hostIPC must be false"),
    "hostNetwork": (pod_spec(hostNetwork=True), "hostNetwork, hostPID, hostIPC must be false"),
    "escalation true": (pod_spec(container(allowPrivilegeEscalation=True)), "allowPrivilegeEscalation must be false"),
    "escalation unset": (pod_spec(NO_CONTEXT), "allowPrivilegeEscalation must be false"),
    "escalation unset on one": (pod_spec(container(), {**NO_CONTEXT, "name": "d"}), "allowPrivilegeEscalation must be"),
}


@pytest.mark.parametrize("case", PSS_CASES)
def test_03_refuses_each_rule_s_bad_case(enforced: Cluster, case: str) -> None:
    spec, message = PSS_CASES[case]
    result = enforced.kubectl("apply", DRY_RUN, "-f", "-", objects=[pod("bad", spec)])
    assert_refused(result, PSS, message)


def test_03_allows_an_ordinary_pod(enforced: Cluster) -> None:
    spec = pod_spec(container(privileged=False), hostPID=False, hostNetwork=False)
    assert_allowed(enforced.kubectl("apply", DRY_RUN, "-f", "-", objects=[pod("good", spec)]))


def test_03_covers_debug_containers(enforced: Cluster) -> None:
    assert_refused(debug(enforced, "sysadmin"), PSS_DEBUG, "securityContext.privileged must be false")
    assert_allowed(debug(enforced, "general"))


# 04


def test_04_refuses_an_exec_into_a_kube_system_pod(enforced: Cluster) -> None:
    etcd = f"etcd-{enforced.node}"
    result = enforced.kubectl("-n", "kube-system", "exec", etcd, "--", "etcdctl", "version")
    assert_refused(result, EXEC, "Exec into pods in 'kube-system' is forbidden")


@pytest.mark.parametrize("namespace", NO_EXEC_NAMESPACES)
def test_04_refuses_every_namespace_the_old_file_listed(enforced: Cluster, namespace: str) -> None:
    assert_refused(raw_exec(enforced, namespace), EXEC, f"'{namespace}'")


def test_04_allows_an_exec_elsewhere(enforced: Cluster) -> None:
    result = enforced.kubectl("exec", "running", "--", "bash", "-c", "echo inside")
    assert_allowed(result)
    assert result.stdout.strip() == "inside"


# 05


@pytest.mark.parametrize("role", FORBIDDEN_ROLES)
@pytest.mark.parametrize("kind", ["clusterrolebinding", "rolebinding"])
def test_05_refuses_every_role_the_old_file_listed(enforced: Cluster, kind: str, role: str) -> None:
    assert_refused(bind(enforced, kind, role), BINDINGS)


@pytest.mark.parametrize("kind", ["clusterrolebinding", "rolebinding"])
def test_05_allows_an_ordinary_binding(enforced: Cluster, kind: str) -> None:
    assert_allowed(bind(enforced, kind, "view"))


def test_05_exempts_break_glass_admin_alone(enforced: Cluster) -> None:
    assert_allowed(bind(enforced, "clusterrolebinding", "cluster-admin", *BREAK_GLASS))
    assert_refused(bind(enforced, "clusterrolebinding", "cluster-admin", *OTHER_ADMIN), BINDINGS)


# policy-check.yml


def workflow_step(name: str) -> str:
    text = POLICY_CHECK.read_text(encoding="utf-8")
    match = re.search(rf"^      - name: {name}\n        run: \|\n((?:          .*\n|\n)+)", text, re.MULTILINE)
    assert match, f"policy-check.yml has no {name!r} step"
    return textwrap.dedent(match.group(1))


def test_policy_check_runs_the_files_through_its_pinned_cli(cluster: Cluster) -> None:
    """The kyverno job's apply step, run on the release it installs, from that release's image on the node."""
    release = re.search(r"release: (v\S+)", POLICY_CHECK.read_text(encoding="utf-8"))
    assert release, "policy-check.yml pins no Kyverno CLI release"
    image = f"reg.kyverno.io/kyverno/kyverno-cli:{release.group(1)}"
    cluster.must("docker", "exec", cluster.node, "crictl", "pull", image, timeout=120)

    repo = cluster.workdir / "reader"
    shutil.copytree(POLICY_DIR, repo / "kyverno")
    (repo / "k8s").mkdir()
    bin_dir = cluster.workdir / "bin"
    bin_dir.mkdir()
    shim = bin_dir / "kyverno"
    shim.write_text(
        "#!/bin/sh\n"
        f"exec docker exec {cluster.node} ctr -n k8s.io run --rm --cwd /reader "
        "--mount type=bind,src=/reader,dst=/reader,options=rbind:ro "
        f'{image} "cli-$$" /ko-app/kubectl-kyverno "$@"\n',
        encoding="utf-8",
    )
    shim.chmod(0o755)

    def step(manifest: dict, broken_policy: bool = False) -> Result:
        (repo / "k8s" / "manifest.yaml").write_text(json.dumps(manifest), encoding="utf-8")
        if broken_policy:
            with (repo / "kyverno" / "06-broken.yaml").open("w", encoding="utf-8") as file:
                file.write("kind: ValidatingPolicy\nspec: [oops\n")
        cluster.must("docker", "exec", cluster.node, "rm", "-rf", "/reader")
        cluster.must("docker", "cp", str(repo), f"{cluster.node}:/reader")
        return subprocess.run(
            ["bash", "-e", "-c", workflow_step("apply")],
            env={**cluster.env, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"},
            cwd=repo,
            capture_output=True,
            text=True,
            timeout=90,
        )

    good = step(pod("good", pod_spec()))
    assert good.returncode == 0, good.stdout + good.stderr
    assert f"Applying {len(POLICIES)} policy rule(s) to 1 resource(s)" in good.stdout, good.stdout

    bad = step(controller("Deployment", "bad", pod_spec(host_path="/var/lib/etcd")))
    assert bad.returncode != 0, bad.stdout
    assert HOSTPATHS in bad.stdout, bad.stdout

    broken = step(pod("good", pod_spec()), broken_policy=True)
    assert broken.returncode != 0, "a policy file the CLI cannot read passed the job: " + broken.stdout


# Falco beside the rest of Layer 2. Its own tests are in test_kit_falco_rules.py and, for what
# needs a kernel it can load a probe into, e2e_rootful/.


@pytest.fixture
def with_vap(enforced: Cluster) -> Iterator[Cluster]:
    """The enforced cluster with the kit's ValidatingAdmissionPolicy applied and answering."""
    enforced.must("kubectl", "apply", "-f", str(VAP))
    privileged = pod("privileged", pod_spec(PRIVILEGED))
    refusal = "ValidatingAdmissionPolicy 'deny-privileged-containers'"
    try:
        wait_until(
            "the VAP refusing",
            lambda: refusal in enforced.kubectl("apply", DRY_RUN, "-f", "-", objects=[privileged]).stderr,
        )
        yield enforced
    finally:
        enforced.must("kubectl", "delete", "-f", str(VAP))


def read_objects(text: str) -> list[dict]:
    """Objects from `kubectl -o json`, which writes one after another when it made several."""
    decoder, objects, at = json.JSONDecoder(), [], 0
    while text[at:].strip():
        at += len(text[at:]) - len(text[at:].lstrip())
        found, at = decoder.raw_decode(text, at)
        objects += found["items"] if found["kind"] == "List" else [found]
    return objects


def test_every_pod_of_the_documented_falco_install_is_admitted(with_vap: Cluster) -> None:
    """The chart's workloads, and a pod from each one's template, since the VAP judges pods alone."""
    argv = falco_install(README)
    assert argv[:3] == ["helm", "upgrade", "--install"], argv
    repo_add, *_ = readme_falco_steps().splitlines()
    for command in (shlex.split(repo_add), ["helm", "template", *argv[3:]]):
        done = subprocess.run(command, env=with_vap.env, cwd=README.parent, capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stderr
    listed = with_vap.must("kubectl", "create", "--dry-run=client", "-o", "json", "-f", "-", stdin=done.stdout)
    objects = [item for item in read_objects(listed) if item["kind"] != "Pod"]  # drops the chart's `helm test` pod
    for item in objects:
        if item["kind"] != "ServiceAccount":
            item["metadata"]["name"] += "-again"  # the install holds the names, and 02 and 03 pass an unchanged spec

    accounts = [item for item in objects if item["kind"] == "ServiceAccount"]
    assert_allowed(with_vap.kubectl("apply", "-n", "falco", "-f", "-", objects=accounts))
    workloads = [item for item in objects if item["kind"] in ("DaemonSet", "Deployment", "StatefulSet")]
    assert {item["kind"] for item in workloads} == {"DaemonSet", "Deployment", "StatefulSet"}
    pods = []
    for item in workloads:
        template = item["spec"]["template"]
        claims = [{"name": claim["metadata"]["name"]} for claim in item["spec"].get("volumeClaimTemplates", [])]
        spec = {**template["spec"], "volumes": [*template["spec"].get("volumes", []), *claims]}
        metadata = {"name": item["metadata"]["name"], "annotations": template["metadata"].get("annotations", {})}
        pods.append({"apiVersion": "v1", "kind": "Pod", "metadata": metadata, "spec": spec})
    assert_allowed(with_vap.kubectl("apply", DRY_RUN, "-n", "falco", "-f", "-", objects=workloads + pods))


FALCO_PATHS = ["/boot", "/etc", "/proc", "/sys/kernel"]
FALCO_WRITABLE_PATHS = ["/run/containerd", "/run/crio", "/run/k3s/containerd"]


def falco_pod(paths: list[str], namespace: str = "falco", account: str = "falco", read_only: bool = True) -> dict:
    """A pod that mounts each path in its container, as the chart's DaemonSet does."""
    volumes = [{"name": f"host-{index}", "hostPath": {"path": path}} for index, path in enumerate(paths)]
    mounts = [{"name": v["name"], "mountPath": f"/host/{v['name']}", "readOnly": read_only} for v in volumes]
    made = pod("like-falco", pod_spec({**container(), "volumeMounts": mounts}, volumes=volumes, serviceAccountName=account))
    made["metadata"]["namespace"] = namespace
    return made


FALCO_REFUSALS = {
    "another path": (falco_pod(["/var/lib/etcd"]), "/var/lib/etcd"),
    "a path below an exempt one": (falco_pod(["/etc/kubernetes"]), "/etc/kubernetes"),
    "the directory above an exempt one": (falco_pod(["/sys"]), "/sys"),
    "a path below exempt /proc": (falco_pod(["/proc/sys"]), "/proc/sys"),
    "the runtime sockets": (falco_pod(["/var/run"]), "/var/run"),
    "the directory above containerd's": (falco_pod(["/run"]), "/run"),
    "a path below containerd's": (falco_pod(["/run/containerd/containerd.sock"]), "/run/containerd/containerd.sock"),
    "a path below CRI-O's": (falco_pod(["/run/crio/crio.sock"]), "/run/crio/crio.sock"),
    "CRI-O's by its other name": (falco_pod(["/var/run/crio"]), "/var/run/crio"),
    "the directory above k3s's": (falco_pod(["/run/k3s"]), "/run/k3s"),
    "Docker's socket": (falco_pod(["/run/docker.sock"]), "/run/docker.sock"),
    "a writable mount": (falco_pod(["/etc"], read_only=False), "/etc"),
    "another account in its namespace": (falco_pod(["/etc"], account="default"), "/etc"),
    "its account name in another namespace": (falco_pod(["/etc"], namespace="default"), "/etc"),
    **{f"{path} for another account": (falco_pod([path], account="default"), path) for path in FALCO_WRITABLE_PATHS},
    **{f"{path} in another namespace": (falco_pod([path], namespace="default"), path) for path in FALCO_WRITABLE_PATHS},
}


@pytest.fixture(scope="module")
def falco_accounts(enforced: Cluster) -> Cluster:
    """A `falco` service account in both namespaces, so that only a policy can refuse the pods."""
    for namespace in ("falco", "default"):
        account = {"apiVersion": "v1", "kind": "ServiceAccount", "metadata": {"name": "falco", "namespace": namespace}}
        assert_allowed(enforced.kubectl("apply", "-f", "-", objects=[account]))
    return enforced


def test_02_lets_falco_read_four_host_paths(falco_accounts: Cluster) -> None:
    assert_allowed(falco_accounts.kubectl("apply", DRY_RUN, "-f", "-", objects=[falco_pod(FALCO_PATHS)]))


def test_02_lets_falco_mount_the_runtimes_directories_writable(falco_accounts: Cluster) -> None:
    writable = falco_pod(FALCO_WRITABLE_PATHS, read_only=False)
    assert_allowed(falco_accounts.kubectl("apply", DRY_RUN, "-f", "-", objects=[writable]))


@pytest.mark.parametrize("case", FALCO_REFUSALS)
def test_02_exempts_nothing_wider_than_that(falco_accounts: Cluster, case: str) -> None:
    refused, path = FALCO_REFUSALS[case]
    result = falco_accounts.kubectl("apply", DRY_RUN, "-f", "-", objects=[refused])
    assert_refused(result, HOSTPATHS, f"HostPath '{path}' is forbidden")
