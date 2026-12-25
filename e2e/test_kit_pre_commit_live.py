# ABOUTME: Runs the kit's .pre-commit-config.yaml with --all-files on a branch of a repo holding only the installed kit files (#72).
# ABOUTME: Needs the network the first time, for pre-commit to build each tool; fails, never skips, without it.

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
KIT = REPO_ROOT / "guardrails-three-layer"
PRE_COMMIT = Path(sys.executable).parent / "pre-commit"
# The first run on a host builds eight tools, three of them with Go.
TIMEOUT = 900

BAD_POD = """\
apiVersion: v1
kind: Pod
metadata:
  name: bad
spec:
  containers:
    - name: app
      image: nginx
      securityContext:
        privileged: true
"""


def run(repo: Path, *command: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command, cwd=repo, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=TIMEOUT
    )


def ok(repo: Path, *command: str) -> None:
    result = run(repo, *command)
    assert result.returncode == 0, f"$ {' '.join(command)}\n{result.stdout}{result.stderr}"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Every file the kit copies into a reader's repo, staged on a branch."""
    assert PRE_COMMIT.exists(), f"{PRE_COMMIT} is missing: run `uv sync` for the pinned pre-commit"
    ok(tmp_path, "git", "init", "-q", "-b", "add-the-kit")
    ok(tmp_path, str(KIT / "bin" / "install-layer-1.sh"))
    ok(tmp_path, str(KIT / "bin" / "install-layer-3.sh"))
    # START_HERE.md's Path B copies this one; no install script does.
    shutil.copytree(KIT / "layer-1-git-ci" / "terraform", tmp_path / "terraform")
    ok(tmp_path, "git", "add", "-A")
    return tmp_path


def test_every_check_passes_on_the_kits_own_files(repo: Path) -> None:
    result = run(repo, str(PRE_COMMIT), "run", "--all-files", "--color=never")
    report = result.stdout + result.stderr
    assert result.returncode == 0, report
    marks = dict(re.findall(r"^(\S.*?)\.{3,}.*?(Passed|Failed|Skipped)$", report, flags=re.MULTILINE))
    assert marks.get("Checkov") == "Passed", report
    # The kit installs no Kubernetes manifests, so kube-linter has nothing to read.
    assert {name for name, mark in marks.items() if mark != "Passed"} == {"KubeLinter"}, report


def test_checkov_fails_on_a_privileged_pod(repo: Path) -> None:
    """checkov also exits 0 when it reads nothing, so show it reading a file it should refuse."""
    (repo / "k8s").mkdir()
    (repo / "k8s" / "pod.yaml").write_text(BAD_POD, encoding="utf-8")
    ok(repo, "git", "add", "k8s")
    result = run(repo, str(PRE_COMMIT), "run", "checkov", "--all-files", "--color=never")
    assert result.returncode != 0, result.stdout
    assert "CKV_K8S_16" in result.stdout, result.stdout
