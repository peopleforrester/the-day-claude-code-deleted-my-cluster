# ABOUTME: Applies the kit's five Kyverno files to a kind cluster it creates and shows each one refusing its bad case.
# ABOUTME: Needs docker, kind, kubectl, helm and the network; fails, never skips, without them (#66).

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
KIT = REPO_ROOT / "guardrails-three-layer"
POLICY_DIR = KIT / "layer-2-kubernetes" / "kyverno"
POLICY_CHECK = KIT / "layer-1-git-ci" / ".github" / "workflows" / "policy-check.yml"

TOOLS = ("docker", "kind", "kubectl", "helm")
CHART_REPO = "https://kyverno.github.io/kyverno/"
CHART_VERSION = "3.10.0"  # Kyverno 1.20.0
KYVERNO_IMAGE_TAG = "v1.20.0"

VPOL = "validatingpolicies.policies.kyverno.io"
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
# The old file matched everything below these three with a regex.
FORBIDDEN_SUBPATHS = ["/etc/kubernetes/pki", "/var/lib/etcd/member", "/etc/netplan/01-netcfg.yaml"]
FORBIDDEN_ROLES = (
    "cluster-admin system:masters system:node system:kube-scheduler system:kube-controller-manager"
).split()

DRY_RUN = "--dry-run=server"
BREAK_GLASS = ("--as=break-glass-admin", "--as-group=system:masters")
OTHER_ADMIN = ("--as=someone-else", "--as-group=system:masters")

Result = subprocess.CompletedProcess[str]


def require_tools() -> None:
    missing = [tool for tool in TOOLS if not shutil.which(tool)]
    if missing:
        pytest.fail(f"not on PATH: {', '.join(missing)}. This test builds a kind cluster and needs {', '.join(TOOLS)}.")
    info = subprocess.run(["docker", "info"], capture_output=True, text=True, timeout=60)
    if info.returncode != 0:
        pytest.fail(f"docker is not available, and kind needs it: `docker info` said {info.stderr.strip()!r}")


class Cluster:
    """A kind cluster reached only through a kubeconfig file of its own."""

    def __init__(self, workdir: Path) -> None:
        self.name = f"kit-layer2-{uuid.uuid4().hex[:8]}"
        self.node = f"{self.name}-control-plane"
        self.workdir = workdir
        self.kubeconfig = workdir / "kubeconfig"
        # Replaces any KUBECONFIG the caller has, so no command here can reach their context.
        self.env = {**os.environ, "KUBECONFIG": str(self.kubeconfig)}

    def run(self, *args: str, stdin: str | None = None, timeout: int = 60) -> Result:
        return subprocess.run(
            args, input=stdin, env=self.env, cwd=self.workdir, capture_output=True, text=True, timeout=timeout
        )

    def must(self, *args: str, stdin: str | None = None, timeout: int = 60) -> str:
        result = self.run(*args, stdin=stdin, timeout=timeout)
        assert result.returncode == 0, f"{' '.join(args)} exited {result.returncode}:\n{result.stdout}{result.stderr}"
        return result.stdout

    def kubectl(self, *args: str, objects: list[dict] | None = None) -> Result:
        stdin = None if objects is None else json.dumps({"apiVersion": "v1", "kind": "List", "items": objects})
        return self.run("kubectl", *args, stdin=stdin)

    def create(self) -> None:
        self.must("kind", "create", "cluster", "--name", self.name, "--kubeconfig", str(self.kubeconfig), timeout=600)
        # Helm 4.2.1's default wait sat out its whole timeout before the chart's first hook.
        self.must(
            *("helm", "install", "kyverno", "kyverno", "--repo", CHART_REPO, "--version", CHART_VERSION),
            *("--namespace", "kyverno", "--create-namespace", "--wait=legacy", "--timeout", "5m"),
            timeout=360,
        )

    def delete(self) -> None:
        self.must("kind", "delete", "cluster", "--name", self.name, "--kubeconfig", str(self.kubeconfig), timeout=180)


@pytest.fixture(scope="module")
def cluster() -> Iterator[Cluster]:
    require_tools()
    (REPO_ROOT / "tmp").mkdir(exist_ok=True)
    workdir = Path(tempfile.mkdtemp(prefix="kit-layer2-", dir=REPO_ROOT / "tmp"))
    made = Cluster(workdir)
    try:
        made.create()
        yield made
    finally:
        try:
            made.delete()
        finally:
            shutil.rmtree(workdir)


def container(image: str = "example.invalid/none", **security: object) -> dict:
    return {"name": "c", "image": image, "securityContext": {"allowPrivilegeEscalation": False, **security}}


def pod_spec(*containers: dict, host_path: str | None = None, **fields: object) -> dict:
    spec: dict = {"containers": list(containers) or [container()], **fields}
    if host_path is not None:
        spec["volumes"] = [{"name": "host", "hostPath": {"path": host_path}}]
    return spec


def pod(name: str, spec: dict) -> dict:
    return {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": name, "namespace": "default"}, "spec": spec}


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


def wait_until(what: str, check: Callable[[], bool], seconds: int = 60) -> None:
    deadline = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < deadline, f"{what}: not within {seconds}s"
        time.sleep(1)


def label(cluster: Cluster, namespace: str, *who: str) -> Result:
    return cluster.kubectl(*who, "label", "namespace", namespace, "kit-test=1", "--overwrite", DRY_RUN)


def raw_exec(cluster: Cluster, namespace: str) -> Result:
    """The API call behind `kubectl exec`, which is checked before the API server looks for the pod."""
    path = f"/api/v1/namespaces/{namespace}/pods/none/exec?command=true"
    return cluster.kubectl("create", "--raw", path, "-f", os.devnull)


def bind(cluster: Cluster, kind: str, role: str, *who: str) -> Result:
    return cluster.kubectl(*who, "create", kind, "kit-test", f"--clusterrole={role}", "--user=agent", DRY_RUN)


@pytest.fixture(scope="module")
def shipped(cluster: Cluster) -> dict[str, dict]:
    """The files applied as they ship, once Kyverno reports every policy ready."""
    # Every ValidatingPolicy write goes through Kyverno's own webhook, whose
    # registration can trail its pods' readiness by a moment.
    wait_until("applying the files", lambda: cluster.kubectl("apply", "-f", str(POLICY_DIR)).returncode == 0)

    def live() -> dict[str, dict]:
        items = json.loads(cluster.must("kubectl", "get", "-f", str(POLICY_DIR), "-o", "json"))["items"]
        return {item["metadata"]["name"]: item for item in items}

    def ready(item: dict) -> bool:
        return item.get("status", {}).get("conditionStatus", {}).get("ready") is True

    wait_until("Kyverno reporting the policies ready", lambda: all(ready(item) for item in live().values()))
    return live()


@pytest.fixture(scope="module")
def enforced(cluster: Cluster, shipped: dict[str, dict]) -> Cluster:
    """The cluster with every policy set to Deny, once each one has refused something."""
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

    patch = json.dumps({"spec": {"validationActions": ["Deny"]}})
    cluster.must("kubectl", "patch", VPOL, *sorted(shipped), "--type=merge", "-p", patch)

    def apply(spec: dict) -> Result:
        return cluster.kubectl("apply", DRY_RUN, "-f", "-", objects=[pod("canary", spec)])

    canaries: dict[str, Callable[[], Result]] = {
        NAMESPACES: lambda: label(cluster, "monitoring"),
        HOSTPATHS: lambda: apply(pod_spec(host_path="/etc")),
        PSS: lambda: apply(pod_spec(hostPID=True)),
        PSS_DEBUG: lambda: debug(cluster, "sysadmin"),
        EXEC: lambda: raw_exec(cluster, "kube-public"),
        BINDINGS: lambda: bind(cluster, "clusterrolebinding", "cluster-admin"),
    }
    assert set(canaries) == set(shipped), "a policy in the files has no case here"
    for policy, probe in canaries.items():
        wait_until(f"{policy} enforcing", lambda: names_policy(probe().stderr, policy))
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


def test_kyverno_is_the_version_the_files_are_written_for(cluster: Cluster) -> None:
    image = cluster.must(
        *("kubectl", "-n", "kyverno", "get", "deployment", "kyverno-admission-controller"),
        *("-o", "jsonpath={.spec.template.spec.containers[0].image}"),
    )
    assert image.endswith(f":{KYVERNO_IMAGE_TAG}"), image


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


def test_02_refuses_every_path_the_old_file_listed(enforced: Cluster) -> None:
    paths = FORBIDDEN_PATHS + FORBIDDEN_SUBPATHS
    pods = [pod(f"path-{index}", pod_spec(host_path=path)) for index, path in enumerate(paths)]
    result = enforced.kubectl("apply", DRY_RUN, "-f", "-", objects=pods)
    assert_refused(result, HOSTPATHS, *(f"HostPath '{path}' is forbidden" for path in paths))
    assert not result.stdout.strip(), result.stdout


def test_02_allows_an_ordinary_pod(enforced: Cluster) -> None:
    pods = [pod("no-volume", pod_spec()), pod("other-path", pod_spec(host_path="/srv/data"))]
    assert_allowed(enforced.kubectl("apply", DRY_RUN, "-f", "-", objects=pods))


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


PRIVILEGED = {"name": "p", "image": "example.invalid/none", "securityContext": {"privileged": True}}
NO_CONTEXT = {"name": "c", "image": "example.invalid/none"}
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
