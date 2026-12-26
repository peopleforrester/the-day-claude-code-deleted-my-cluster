# ABOUTME: Runs the gitleaks job's first-push step from security-scan.yml, download included, on repos whose first commit has no parent.
# ABOUTME: Needs the network, curl and git; fails, never skips, without them (#91).

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

from tests.kit_branch_protection import SECURITY_SCAN

STEP = "scan first push"
RULE = "generic-api-key"  # the gitleaks rule LEAK breaks
# Made here, so no scanner finds a secret in this file. GitHub's push protection does not know its form.
SECRET = hashlib.sha256(b"not a real key").hexdigest()[:40]
LEAK = f'api_key = "{SECRET}"\n'


def scanned_commits(log: str) -> int:
    """How many commits gitleaks says it read. It leaves out a commit that adds no line."""
    found = re.findall(r"(\d+) commits scanned\.", log)
    assert len(found) == 1, log
    return int(found[0])


def git(repo: Path, *args: str) -> str:
    identity = ["-c", "user.name=Reader", "-c", "user.email=reader@example.com", "-c", "commit.gpgsign=false"]
    result = subprocess.run(["git", *identity, *args], cwd=repo, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def commit(repo: Path, name: str, text: str | None) -> None:
    """One commit that writes the file, or removes it when there is no text."""
    if text is None:
        (repo / name).unlink()
    else:
        (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "--all")
    git(repo, "commit", "--quiet", "-m", f"change {name}")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    made = tmp_path / "repo"
    made.mkdir()
    git(made, "init", "--quiet", "--initial-branch=main")
    return made


def scan(repo: Path) -> tuple[int, str]:
    """The step as GitHub runs it after a push of HEAD: its exit code and its log."""
    job = yaml.safe_load(SECURITY_SCAN.read_text(encoding="utf-8"))["jobs"]["gitleaks"]
    steps = [step for step in job["steps"] if step.get("name") == STEP]
    assert len(steps) == 1, steps
    runner_temp = repo.parent / "runner"
    runner_temp.mkdir()
    result = subprocess.run(
        ["bash", "-e", "-c", steps[0]["run"]],
        cwd=repo,
        env={
            **os.environ,
            **job["env"],
            **steps[0]["env"],
            "RUNNER_TEMP": str(runner_temp),
            "GITHUB_WORKSPACE": str(repo),
            "GITHUB_SHA": git(repo, "rev-parse", "HEAD"),
        },
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=300,
    )
    assert "gitleaks.tar.gz: OK" in result.stdout, f"no gitleaks; this suite needs the network: {result.stdout}"
    return result.returncode, result.stdout


def test_every_commit_of_a_clean_first_push_is_scanned(repo: Path) -> None:
    commit(repo, "one.txt", "one\n")
    commit(repo, "two.txt", "two\n")
    code, log = scan(repo)
    assert code == 0, log
    assert scanned_commits(log) == 2


@pytest.mark.parametrize("place", ["first", "middle", "merged"])
def test_a_secret_in_any_commit_of_a_first_push_fails(repo: Path, place: str) -> None:
    """Each secret is gone from the last commit, so only a scan of the history finds it."""
    if place != "first":
        commit(repo, "one.txt", "one\n")
    if place == "merged":
        git(repo, "switch", "--quiet", "-c", "side")
    commit(repo, "settings.ini", LEAK)
    commit(repo, "settings.ini", None)
    if place == "merged":
        git(repo, "switch", "--quiet", "main")
        commit(repo, "two.txt", "two\n")
        git(repo, "merge", "--quiet", "--no-edit", "side")
    commit(repo, "last.txt", "last\n")
    code, log = scan(repo)
    assert code == 1, log
    assert RULE in log and "leaks found: 1" in log, log
    assert SECRET not in log, "the log prints the secret"
