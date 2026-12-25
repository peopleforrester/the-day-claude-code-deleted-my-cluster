# ABOUTME: Holds START_HERE.md's Path A command to the fields GitHub requires and to checks the kit's workflow reports.
# ABOUTME: Also holds the live suite in e2e_github/ to failing before it touches a repo it was not given empty (#70).

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.kit_branch_protection import SECURITY_SCAN, path_a, push_step, request_body, required_checks

REPO_ROOT = Path(__file__).resolve().parent.parent
LIVE_SUITE = "e2e_github/test_branch_protection_live.py"

# "Update branch protection" in GitHub's REST reference, read 2026-12-25: these
# four are required, and each may be null.
REQUIRED_FIELDS = {"required_status_checks", "enforce_admins", "required_pull_request_reviews", "restrictions"}


def test_path_a_sends_every_field_github_requires() -> None:
    body = request_body(path_a())
    assert set(body) >= REQUIRED_FIELDS, f"missing: {REQUIRED_FIELDS - set(body)}"
    assert body["restrictions"] is None, "naming people here works on an organization's repo only"
    assert body["required_status_checks"].keys() >= {"strict", "contexts"}
    assert body["enforce_admins"] is True
    assert body["required_pull_request_reviews"]["required_approving_review_count"] == 1


def test_a_dotted_key_is_refused_as_the_flat_name_gh_makes_of_it() -> None:
    with pytest.raises(AssertionError, match="one flat field name"):
        request_body("gh api x -F required_status_checks.strict=true")


def test_path_a_requires_checks_under_the_names_github_gives_them() -> None:
    """A check run from Actions is named for its job, without the workflow's name."""
    jobs = re.findall(r"^    name: (.+)$", SECURITY_SCAN.read_text(encoding="utf-8"), flags=re.MULTILINE)
    assert "checkov" in jobs, jobs
    assert required_checks(), "Path A requires no checks"
    assert set(required_checks()) <= set(jobs)


def test_the_guide_pushes_before_it_protects_main() -> None:
    assert push_step().split() == ["git", "push"]


def run_live_suite(tmp_path: Path, gh: str, **env: str) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """The live suite with a stub gh and git first on PATH, and every call they got."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls"
    calls.touch()
    # Listing this checkout's files is what the suite's imports do; any other git call is logged and fails.
    listing = f'case "$*" in *" ls-files") exec "{shutil.which("git")}" "$@";; esac'
    for tool, before, body in (("gh", ":", gh), ("git", listing, "exit 1")):
        stub = bin_dir / tool
        stub.write_text(f'#!/bin/sh\n{before}\necho "{tool} $*" >> "{calls}"\n{body}\n', encoding="utf-8")
        stub.chmod(0o755)
    clean = {k: v for k, v in os.environ.items() if k != "KIT_EMPTY_GITHUB_REPO"}
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", LIVE_SUITE],
        cwd=REPO_ROOT,
        env={**clean, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", **env},
        capture_output=True,
        text=True,
        timeout=60,
    )
    return result, calls.read_text(encoding="utf-8").splitlines()


def test_the_live_suite_fails_without_a_repo_named(tmp_path: Path) -> None:
    result, calls = run_live_suite(tmp_path, "exit 0")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "KIT_EMPTY_GITHUB_REPO" in result.stdout
    assert "skipped" not in result.stdout
    assert calls == []


@pytest.mark.parametrize(
    ("view", "says"),
    [
        ('{"isEmpty":false,"isPrivate":true,"viewerPermission":"ADMIN"}', "has commits"),
        ('{"isEmpty":true,"isPrivate":true,"viewerPermission":"WRITE"}', "needs admin rights"),
    ],
    ids=["not-empty", "not-admin"],
)
def test_the_live_suite_leaves_a_repo_it_cannot_use_alone(tmp_path: Path, view: str, says: str) -> None:
    result, calls = run_live_suite(tmp_path, f"echo '{view}'", KIT_EMPTY_GITHUB_REPO="owner/name")
    assert result.returncode == 1, result.stdout + result.stderr
    assert says in result.stdout
    assert "skipped" not in result.stdout
    assert calls == ["gh repo view owner/name --json isEmpty,isPrivate,viewerPermission"]
