# ABOUTME: The kind clusters the kit's live tests make, empty or with Kyverno on it, and the pods they send to them.
# ABOUTME: Fails, never skips, when docker, kind, kubectl or helm is missing; always deletes its cluster (#66, #67).

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from e2e.kit_falco import helm_env
from e2e.kit_layer2_docs import readme_kyverno_steps

REPO_ROOT = Path(__file__).resolve().parent.parent
KIT = REPO_ROOT / "guardrails-three-layer"
LAYER_2 = KIT / "layer-2-kubernetes"
POLICY_DIR = LAYER_2 / "kyverno"

TOOLS = ("docker", "kind", "kubectl", "helm")
# The Kubernetes the kit's documents name, from the images kind 0.33.0's release notes list.
NODE_IMAGE = "kindest/node:v1.37.0@sha256:a1ed56cfb0e7b93589bdf97c8cd566405a265939e3620fc4f5de89adff580ae5"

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
        self.env = helm_env({**os.environ, "KUBECONFIG": str(self.kubeconfig)}, workdir)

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

    def script(self, script: str, cwd: Path, timeout: int = 60, **env: str) -> Result:
        """A documented block of commands, stopping at the first that fails."""
        return subprocess.run(
            ["bash", "-e", "-c", script],
            env={**self.env, **env},
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )

    def must_script(self, script: str, cwd: Path, timeout: int = 60) -> str:
        result = self.script(script, cwd, timeout)
        assert result.returncode == 0, f"{script}\nexited {result.returncode}:\n{result.stdout}{result.stderr}"
        return result.stdout

    def create(self) -> None:
        self.must(
            *("kind", "create", "cluster", "--name", self.name, "--image", NODE_IMAGE),
            *("--kubeconfig", str(self.kubeconfig)),
            timeout=600,
        )

    def delete(self) -> None:
        self.must("kind", "delete", "cluster", "--name", self.name, "--kubeconfig", str(self.kubeconfig), timeout=180)


@contextmanager
def empty_cluster() -> Iterator[Cluster]:
    """A kind cluster with nothing installed, deleted on the way out whatever happened."""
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


@contextmanager
def kit_cluster() -> Iterator[Cluster]:
    """A kind cluster with Kyverno on it, installed by the README's commands."""
    with empty_cluster() as made:
        made.must_script(readme_kyverno_steps(), LAYER_2, timeout=420)
        yield made


def container(image: str = "example.invalid/none", **security: object) -> dict:
    return {"name": "c", "image": image, "securityContext": {"allowPrivilegeEscalation": False, **security}}


def pod_spec(*containers: dict, host_path: str | None = None, **fields: object) -> dict:
    spec: dict = {"containers": list(containers) or [container()], **fields}
    if host_path is not None:
        spec["volumes"] = [{"name": "host", "hostPath": {"path": host_path}}]
    return spec


def pod(name: str, spec: dict) -> dict:
    return {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": name, "namespace": "default"}, "spec": spec}


def wait_until(what: str, check: Callable[[], bool], seconds: int = 60) -> None:
    deadline = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < deadline, f"{what}: not within {seconds}s"
        time.sleep(1)
