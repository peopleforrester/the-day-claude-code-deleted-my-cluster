# ABOUTME: Follows START_HERE.md through branch protection on an empty GitHub repo, then opens a pull request there.
# ABOUTME: Needs KIT_EMPTY_GITHUB_REPO=owner/name, gh signed in as its admin, git over SSH and jq; fails without them (#70).

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.kit_branch_protection import START_HERE, path_a, push_step, required_checks
from tests.test_kit_clone_paths import CLONE_DIR, REPO_ROOT
from tests.test_kit_empty_repo_install import (
    BIN,
    BRANCH_PROTECTION,
    LAYER_1_HEADING,
    LAYER_3_HEADING,
    documented,
    verdicts,
)

VARIABLE = "KIT_EMPTY_GITHUB_REPO"
BRANCH = "layer-3"
CHECKS_TIMEOUT = 900  # seconds; checkov pulls a large image on GitHub's runner
POLL = 15


@dataclass
class GitHubRepo:
    slug: str
    clone: Path
    env: dict[str, str]
    protected: subprocess.CompletedProcess[str] | None = None

    def run(self, command: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", "-c", command.replace(CLONE_DIR, str(REPO_ROOT))],
            cwd=self.clone,
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=180,
        )

    def ok(self, command: str) -> str:
        result = self.run(command)
        assert result.returncode == 0, f"$ {command}\n{result.stdout}{result.stderr}"
        return result.stdout

    def follow(self, heading: str) -> None:
        """The section's commands in order; the one the guide says is refused must be."""
        for command in documented(START_HERE, heading):
            if command.refusal is None:
                self.ok(command.text)
                continue
            result = self.run(command.text)
            assert result.returncode != 0 and command.refusal in result.stderr, result.stderr


def named_repo() -> str:
    """The repo to work on. It must hold nothing, so the suite cannot overwrite anything."""
    slug = os.environ.get(VARIABLE)
    if not slug:
        pytest.fail(f"set {VARIABLE}=owner/name to an empty GitHub repo you administer. The suite pushes to it.")
    missing = [tool for tool in ("bash", "gh", "git", "jq") if shutil.which(tool) is None]
    if missing:
        pytest.fail(f"not on PATH: {', '.join(missing)}.")
    view = subprocess.run(
        ["gh", "repo", "view", slug, "--json", "isEmpty,viewerPermission"], capture_output=True, text=True, timeout=60
    )
    assert view.returncode == 0, view.stderr
    state = json.loads(view.stdout)
    if not state["isEmpty"]:
        pytest.fail(f"{slug} has commits. Give the suite an empty repo.")
    if state["viewerPermission"] != "ADMIN":
        pytest.fail(f"branch protection needs admin rights on {slug}; gh has {state['viewerPermission']}.")
    return slug


@pytest.fixture(scope="module")
def repo() -> Iterator[GitHubRepo]:
    """The named repo after the guide's Layer 1 section, its push and Path A."""
    slug = named_repo()
    scratch = REPO_ROOT / "tmp"
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="kit-github-", dir=scratch) as workdir:
        clone = Path(workdir) / "repo"
        # A reader's identity, and no signing prompt, whatever the host's git is set to.
        settings = {"user.name": "Reader", "user.email": "reader@example.com", "commit.gpgsign": "false"}
        env = {**os.environ, "GIT_CONFIG_COUNT": str(len(settings)), "GIT_TERMINAL_PROMPT": "0"}
        for i, (key, value) in enumerate(settings.items()):
            env |= {f"GIT_CONFIG_KEY_{i}": key, f"GIT_CONFIG_VALUE_{i}": value}
        subprocess.run(
            ["git", "-c", "init.defaultBranch=main", "clone", "--quiet", f"git@github.com:{slug}.git", str(clone)],
            env=env,
            check=True,
            timeout=120,
        )
        made = GitHubRepo(slug, clone, env)
        assert made.ok("git branch --show-current").strip() == "main", "the guide protects main"
        made.follow(LAYER_1_HEADING)
        made.ok(push_step())
        made.protected = made.run(path_a())
        yield made


def test_path_a_exits_0_and_protects_main(repo: GitHubRepo) -> None:
    assert repo.protected is not None
    assert repo.protected.returncode == 0, repo.protected.stdout + repo.protected.stderr
    live = json.loads(repo.ok(f"gh api repos/{repo.slug}/branches/main/protection"))
    assert sorted(live["required_status_checks"]["contexts"]) == sorted(required_checks())
    assert live["enforce_admins"]["enabled"] is True
    print(f"Path A exited 0; main requires {live['required_status_checks']['checks']}")


def test_evaluate_passes_branch_protection(repo: GitHubRepo) -> None:
    report = repo.ok(f"'{BIN / 'evaluate.sh'}'")
    assert verdicts(report, 1)[BRANCH_PROTECTION] == "PASS", report
    print(next(line for line in report.splitlines() if BRANCH_PROTECTION in line))


def required_on(repo: GitHubRepo, pull: str) -> list[dict[str, str]]:
    """The pull request's check runs that GitHub counts as required. gh exits non-zero while any is pending or failed."""
    result = repo.run(f"gh pr checks {pull} --required --json name,workflow,bucket,link")
    if not result.stdout.strip():
        assert "checks reported" in result.stderr, result.stderr
        return []
    return json.loads(result.stdout)


def test_a_pull_request_matches_the_required_checks_to_the_jobs_that_ran(repo: GitHubRepo) -> None:
    """Whether a scan passes depends on the repo it scans, so its result is printed and not asserted."""
    repo.ok(f"git switch --quiet -c {BRANCH}")
    repo.follow(LAYER_3_HEADING)
    repo.ok(f"git push --quiet -u origin {BRANCH}")
    title = "security: add Layer 3 Claude Code hooks"
    pull = repo.ok(f"gh pr create --base main --head {BRANCH} --title '{title}' --body 'Layer 3 of the kit.'").strip()

    deadline = time.monotonic() + CHECKS_TIMEOUT
    while True:
        checks = required_on(repo, pull)
        done = [check for check in checks if check["bucket"] != "pending"]
        if len(done) >= len(required_checks()) or time.monotonic() > deadline:
            break
        print(f"{len(done)} of {len(required_checks())} required checks done")
        time.sleep(POLL)

    assert sorted(check["name"] for check in done) == sorted(required_checks()), checks
    assert {check["workflow"] for check in done} == {"security-scan"}, checks
    assert all("/actions/runs/" in check["link"] for check in done), checks
    print(pull)
    for check in done:
        print(f"required check {check['name']} matched job {check['link']}: {check['bucket']}")
