# ABOUTME: Runs policy-check.yml's conftest job, install step included, with the release it pins and the kit's own Rego.
# ABOUTME: Needs the network and curl; fails, never skips, without them (#73).

from __future__ import annotations

import os
import re
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
LAYER_1 = REPO_ROOT / "guardrails-three-layer" / "layer-1-git-ci"
POLICY_CHECK = LAYER_1 / ".github" / "workflows" / "policy-check.yml"

GOOD = "kind: Pod\nmetadata: {name: good}\nspec: {containers: [{name: app}]}\n"
VIOLATIONS = {
    "terminating-namespace": (
        "kind: Namespace\nmetadata: {name: kube-system, deletionTimestamp: '2026-01-01T00:00:00Z'}\n",
        'Refusing to delete protected namespace "kube-system"',
    ),
    "root-container": (
        "kind: Deployment\nmetadata: {name: bad}\nspec: {template: {spec: {containers: [{name: app}]}}}\n",
        'Container "app" must set securityContext.runAsNonRoot=true',
    ),
    "privileged": (
        "kind: Pod\nmetadata: {name: bad}\n"
        "spec: {containers: [{name: app, securityContext: {privileged: true}}]}\n",
        'Container "app" runs privileged; forbidden.',
    ),
    "host-network": (
        "kind: Pod\nmetadata: {name: bad}\nspec: {hostNetwork: true, containers: [{name: app}]}\n",
        "hostNetwork: true is forbidden.",
    ),
    "host-pid": (
        "kind: Pod\nmetadata: {name: bad}\nspec: {hostPID: true, containers: [{name: app}]}\n",
        "hostPID: true is forbidden.",
    ),
    "host-ipc": (
        "kind: Pod\nmetadata: {name: bad}\nspec: {hostIPC: true, containers: [{name: app}]}\n",
        "hostIPC: true is forbidden.",
    ),
}


def run_step(name: str, cwd: Path, bin_dir: Path) -> subprocess.CompletedProcess[str]:
    text = POLICY_CHECK.read_text(encoding="utf-8")
    steps = re.findall(rf"^      - name: {name}\n        run: \|\n((?:          .*\n|\n)+)", text, re.MULTILINE)
    assert len(steps) == 1, f"policy-check.yml has {len(steps)} steps named {name!r}"
    return subprocess.run(
        ["bash", "-e", "-c", textwrap.dedent(steps[0])],
        cwd=cwd,
        env={**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        timeout=120,
    )


@pytest.fixture(scope="module")
def bin_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The pinned conftest, put there by the install step; its sudo install lands here, not in /usr/local/bin."""
    assert shutil.which("curl"), "curl is not on PATH; the install step needs it"
    bin_dir = tmp_path_factory.mktemp("bin")
    sudo = bin_dir / "sudo"
    sudo.write_text(f'#!/bin/sh\nexec install -m 0755 conftest "{bin_dir}/conftest"\n', encoding="utf-8")
    sudo.chmod(0o755)
    installed = run_step("install conftest", tmp_path_factory.mktemp("download"), bin_dir)
    assert installed.returncode == 0, f"the install step failed; it needs the network: {installed.stderr}"
    assert (bin_dir / "conftest").is_file(), "the install step left no conftest"
    return bin_dir


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A reader's repo with the kit's Rego and a k8s/ directory, and no manifests/."""
    shutil.copytree(LAYER_1 / "policy", tmp_path / "policy")
    (tmp_path / "k8s").mkdir()
    (tmp_path / "k8s" / "pod.yaml").write_text(GOOD, encoding="utf-8")
    return tmp_path


def test_a_clean_manifest_passes(repo: Path, bin_dir: Path) -> None:
    result = run_step("run", repo, bin_dir)
    assert result.returncode == 0, result.stdout + result.stderr
    assert re.search(r"[1-9]\d* tests?, [1-9]\d* passed", result.stdout), result.stdout


@pytest.mark.parametrize(("manifest", "message"), VIOLATIONS.values(), ids=VIOLATIONS.keys())
def test_each_rule_fails_and_prints_its_violation(repo: Path, bin_dir: Path, manifest: str, message: str) -> None:
    """One manifest per deny rule, each breaking that rule and no other."""
    (repo / "manifests").mkdir()
    (repo / "manifests" / "bad.yaml").write_text(manifest, encoding="utf-8")
    result = run_step("run", repo, bin_dir)
    assert result.returncode != 0, result.stdout
    assert message in result.stdout
    assert re.search(r"\b1 failure\b", result.stdout), result.stdout


def test_a_rego_error_fails_and_is_printed(repo: Path, bin_dir: Path) -> None:
    (repo / "policy" / "broken.rego").write_text("package main\ndeny[msg] { oops(\n", encoding="utf-8")
    result = run_step("run", repo, bin_dir)
    assert result.returncode != 0, result.stdout
    assert "rego_parse_error" in result.stderr


def test_a_repo_without_manifests_passes(repo: Path, bin_dir: Path) -> None:
    shutil.rmtree(repo / "k8s")
    result = run_step("run", repo, bin_dir)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Nothing to check" in result.stdout
