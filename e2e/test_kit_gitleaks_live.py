# ABOUTME: Runs the gitleaks job's own scan step from security-scan.yml, download included, on a new repo's first push and on a merge queue's commits.
# ABOUTME: Needs the network, curl and git; fails, never skips, without them (#91, #92).

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.github_expressions import evaluate
from tests.kit_branch_protection import SECURITY_SCAN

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


def scan(repo: Path, event_name: str, event: dict[str, Any]) -> tuple[int, str]:
    """The job's script as GitHub runs it on HEAD for this event: its exit code and its log."""
    job = yaml.safe_load(SECURITY_SCAN.read_text(encoding="utf-8"))["jobs"]["gitleaks"]
    github = {"event_name": event_name, "event": event}
    steps = [step for step in job["steps"] if "if" in step and evaluate(step["if"], github)]
    assert len(steps) == 1 and "run" in steps[0], steps
    step_env = {
        name: str(evaluate(value, github) or "") if value.startswith("${{") else value
        for name, value in steps[0]["env"].items()
    }
    runner_temp = repo.parent / "runner"
    runner_temp.mkdir()
    result = subprocess.run(
        ["bash", "-e", "-c", steps[0]["run"]],
        cwd=repo,
        env={
            **os.environ,
            **job["env"],
            **step_env,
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


def scan_first_push(repo: Path) -> tuple[int, str]:
    return scan(repo, "push", {"created": True})


def scan_merge_queue(repo: Path, base: str) -> tuple[int, str]:
    """GitHub's merge_group payload names the commit the queue built on; GITHUB_SHA is the group's own."""
    head = git(repo, "rev-parse", "HEAD")
    group = {"base_sha": base, "base_ref": "refs/heads/main", "head_sha": head}
    return scan(repo, "merge_group", {"action": "checks_requested", "merge_group": group})


def test_every_commit_of_a_clean_first_push_is_scanned(repo: Path) -> None:
    commit(repo, "one.txt", "one\n")
    commit(repo, "two.txt", "two\n")
    code, log = scan_first_push(repo)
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
    code, log = scan_first_push(repo)
    assert code == 1, log
    assert RULE in log and "leaks found: 1" in log, log
    assert SECRET not in log, "the log prints the secret"


@pytest.fixture
def queue(repo: Path) -> tuple[Path, str]:
    """A repo on the branch GitHub makes for a merge group, and the commit it starts from.

    An old secret sits on main, so a scan that reads more than the queued commits fails.
    """
    commit(repo, "old.ini", LEAK)
    commit(repo, "old.ini", None)
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "switch", "--quiet", "-c", "gh-readonly-queue/main/pr-1")
    return repo, base


def test_only_the_queued_commits_are_scanned_and_clean_ones_pass(queue: tuple[Path, str]) -> None:
    repo, base = queue
    commit(repo, "one.txt", "one\n")
    commit(repo, "two.txt", "two\n")
    code, log = scan_merge_queue(repo, base)
    assert code == 0, log
    assert scanned_commits(log) == 2


@pytest.mark.parametrize("place", ["first", "last", "merged"])
def test_a_secret_in_a_queued_commit_fails(queue: tuple[Path, str], place: str) -> None:
    """A queue that squashes adds one commit per pull request. One that merges brings in the pull request's own."""
    repo, base = queue
    if place == "merged":
        git(repo, "switch", "--quiet", "-c", "side")
        commit(repo, "settings.ini", LEAK)
        commit(repo, "settings.ini", None)
        git(repo, "switch", "--quiet", "-")
        git(repo, "merge", "--quiet", "--no-ff", "--no-edit", "side")
    else:
        files = [("settings.ini", LEAK), ("one.txt", "one\n")]
        for name, text in files if place == "first" else reversed(files):
            commit(repo, name, text)
    code, log = scan_merge_queue(repo, base)
    assert code == 1, log
    assert RULE in log and "leaks found: 1" in log, log
    assert SECRET not in log, "the log prints the secret"


def test_a_base_commit_git_cannot_find_fails(queue: tuple[Path, str]) -> None:
    """gitleaks must not report a range it could not read as clean."""
    repo, _ = queue
    commit(repo, "one.txt", "one\n")
    code, log = scan_merge_queue(repo, "0" * 39 + "1")
    assert code != 0 and "Invalid revision range" in log, log
