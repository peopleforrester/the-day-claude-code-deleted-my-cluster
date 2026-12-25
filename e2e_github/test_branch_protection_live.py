# ABOUTME: Follows START_HERE.md through branch protection on an empty GitHub repo, then opens a clean pull request there and one with a violation.
# ABOUTME: Needs KIT_EMPTY_GITHUB_REPO=owner/name, gh signed in as its admin, git over SSH and jq; fails without them (#70).

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pytest

from e2e.test_kit_pre_commit_live import BAD_POD
from tests.kit_branch_protection import SECURITY_SCAN, START_HERE, path_a, push_step, required_checks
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

VIOLATION_BRANCH = "privileged-pod"
VIOLATION = "CKV_K8S_16"  # checkov's rule against a privileged container
SCAN = "Run bridgecrewio/checkov-action@"
UPLOAD = "Run github/codeql-action/upload-sarif@"


@dataclass
class GitHubRepo:
    slug: str
    private: bool
    clone: Path
    env: dict[str, str]
    protected: subprocess.CompletedProcess[str] | None = None

    def run(self, command: str, answer: str = "") -> subprocess.CompletedProcess[str]:
        """The command in the clone, with `answer` on its standard input."""
        return subprocess.run(
            ["bash", "-c", command.replace(CLONE_DIR, str(REPO_ROOT))],
            cwd=self.clone,
            env=self.env,
            input=answer,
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


def named_repo(variable: str, *tools: str) -> tuple[str, bool]:
    """The repo the variable names, and whether it is private. It must hold nothing, so the suite cannot overwrite anything."""
    slug = os.environ.get(variable)
    if not slug:
        pytest.fail(f"set {variable}=owner/name to an empty GitHub repo you administer. The suite pushes to it.")
    missing = [tool for tool in ("bash", "gh", "git", "jq", *tools) if shutil.which(tool) is None]
    if missing:
        pytest.fail(f"not on PATH: {', '.join(missing)}.")
    view = subprocess.run(
        ["gh", "repo", "view", slug, "--json", "isEmpty,isPrivate,viewerPermission"], capture_output=True, text=True, timeout=60
    )
    assert view.returncode == 0, view.stderr
    state = json.loads(view.stdout)
    if not state["isEmpty"]:
        pytest.fail(f"{slug} has commits. Give the suite an empty repo.")
    if state["viewerPermission"] != "ADMIN":
        pytest.fail(f"branch protection needs admin rights on {slug}; gh has {state['viewerPermission']}.")
    return slug, state["isPrivate"]


@contextmanager
def pushed_repo(slug: str, private: bool) -> Iterator[GitHubRepo]:
    """The repo after the guide's Layer 1 section and its push, ready for either path."""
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
        made = GitHubRepo(slug, private, clone, env)
        assert made.ok("git branch --show-current").strip() == "main", "the guide protects main"
        made.follow(LAYER_1_HEADING)
        made.ok(push_step())
        yield made


@pytest.fixture(scope="module")
def repo() -> Iterator[GitHubRepo]:
    """The named repo after the guide's Layer 1 section, its push and Path A."""
    slug, private = named_repo(VARIABLE)
    with pushed_repo(slug, private) as made:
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


def checks_on(repo: GitHubRepo, pull: str, *flags: str) -> list[dict[str, str]]:
    """The pull request's check runs. gh exits non-zero while any is pending or failed."""
    result = repo.run(f"gh pr checks {pull} {' '.join(flags)} --json name,workflow,bucket,link")
    if not result.stdout.strip():
        assert "checks reported" in result.stderr, result.stderr
        return []
    return json.loads(result.stdout)


def open_pull(repo: GitHubRepo, branch: str, title: str) -> str:
    repo.ok(f"git push --quiet -u origin {branch}")
    return repo.ok(f"gh pr create --base main --head {branch} --title '{title}' --body 'The kit.'").strip()


def finished_scans(repo: GitHubRepo, pull: str) -> dict[str, dict[str, str]]:
    """Every security-scan check on the pull request by job name, once all of them have finished."""
    jobs = set(re.findall(r"^    name: (.+)$", SECURITY_SCAN.read_text(encoding="utf-8"), flags=re.MULTILINE))
    deadline = time.monotonic() + CHECKS_TIMEOUT
    while True:
        checks = {c["name"]: c for c in checks_on(repo, pull) if c["workflow"] == "security-scan"}
        done = {name for name, check in checks.items() if check["bucket"] != "pending"}
        if done >= jobs:
            break
        assert time.monotonic() < deadline, f"unfinished after {CHECKS_TIMEOUT}s: {sorted(jobs - done)}"
        print(f"{len(done)} of {len(jobs)} security-scan jobs done")
        time.sleep(POLL)
    print(pull)
    for name, check in checks.items():
        print(f"{name}: {check['bucket']} {check['link']}")
    return checks


def step_conclusions(repo: GitHubRepo, check: dict[str, str]) -> dict[str, str]:
    """How each step of the check's job ended, by the step's name on GitHub."""
    job = json.loads(repo.ok(f"gh api repos/{repo.slug}/actions/jobs/{check['link'].rsplit('/', 1)[1]}"))
    return {step["name"]: step["conclusion"] for step in job["steps"]}


def ended(steps: dict[str, str], prefix: str) -> str:
    found = [conclusion for name, conclusion in steps.items() if name.startswith(prefix)]
    assert len(found) == 1, f"{len(found)} steps start with {prefix!r}: {steps}"
    return found[0]


def open_layer_3_pull(repo: GitHubRepo) -> str:
    """The guide's Layer 3 section on a branch, as a pull request. The repo then holds only the kit."""
    repo.ok(f"git switch --quiet -c {BRANCH}")
    repo.follow(LAYER_3_HEADING)
    return open_pull(repo, BRANCH, "security: add Layer 3 Claude Code hooks")


@pytest.fixture(scope="module")
def clean_pull(repo: GitHubRepo) -> str:
    return open_layer_3_pull(repo)


@pytest.fixture(scope="module")
def clean_scans(repo: GitHubRepo, clean_pull: str) -> dict[str, dict[str, str]]:
    return finished_scans(repo, clean_pull)


def test_a_pull_request_matches_the_required_checks_to_the_jobs_that_ran(
    repo: GitHubRepo, clean_pull: str, clean_scans: dict[str, dict[str, str]]
) -> None:
    checks = checks_on(repo, clean_pull, "--required")
    assert sorted(check["name"] for check in checks) == sorted(required_checks()), checks
    assert {check["workflow"] for check in checks} == {"security-scan"}, checks
    assert all("/actions/runs/" in check["link"] for check in checks), checks


def test_every_scan_passes_on_the_kits_own_files(clean_scans: dict[str, dict[str, str]]) -> None:
    assert {name: check["bucket"] for name, check in clean_scans.items() if check["bucket"] != "pass"} == {}


def test_results_reach_code_scanning_on_a_public_repo_alone(
    repo: GitHubRepo, clean_pull: str, clean_scans: dict[str, dict[str, str]]
) -> None:
    """A private repo needs GitHub Code Security for that, which the repo named here does not have (#79)."""
    uploads = {name: ended(step_conclusions(repo, clean_scans[name]), UPLOAD) for name in ("checkov", "trivy-fs")}
    print(f"private: {repo.private}; upload steps: {uploads}")
    if repo.private:
        assert set(uploads.values()) == {"skipped"}
        return
    assert set(uploads.values()) == {"success"}
    ref = f"refs/pull/{clean_pull.rsplit('/', 1)[1]}/merge"
    analyses = json.loads(repo.ok(f"gh api 'repos/{repo.slug}/code-scanning/analyses?ref={ref}'"))
    print([(analysis["category"], analysis["tool"]["name"], analysis["results_count"]) for analysis in analyses])
    assert {"checkov", "trivy-fs"} <= {analysis["category"] for analysis in analyses}, analyses


def test_checkov_fails_a_pull_request_with_a_violation(
    repo: GitHubRepo, clean_scans: dict[str, dict[str, str]]
) -> None:
    repo.ok(f"git switch --quiet -c {VIOLATION_BRANCH} {BRANCH}")
    (repo.clone / "k8s").mkdir()
    (repo.clone / "k8s" / "pod.yaml").write_text(BAD_POD, encoding="utf-8")
    repo.ok("git add k8s && git commit --quiet -m 'feat: add a privileged pod'")
    scans = finished_scans(repo, open_pull(repo, VIOLATION_BRANCH, "feat: add a privileged pod"))

    assert scans["checkov"]["bucket"] == "fail"
    steps = step_conclusions(repo, scans["checkov"])
    assert ended(steps, SCAN) == "failure", steps
    assert ended(steps, UPLOAD) == ("skipped" if repo.private else "success"), steps
    log = repo.ok(f"gh api repos/{repo.slug}/actions/jobs/{scans['checkov']['link'].rsplit('/', 1)[1]}/logs")
    assert VIOLATION in log, "the job's log does not name the violation"
