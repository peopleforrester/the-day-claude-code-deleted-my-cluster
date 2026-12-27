# ABOUTME: Holds START_HERE.md's Path A command and Path B's Terraform ruleset to checks the kit's workflows report on every pull request.
# ABOUTME: Also holds the live suites in e2e_github/ to failing before they touch a repo they were not given empty (#70, #78, #91).

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.kit_branch_protection import (
    RULESET,
    SECURITY_SCAN,
    START_HERE,
    WORKFLOWS,
    name_repository,
    path_a,
    path_a_checks,
    path_b,
    push_step,
    request_body,
    required_checks,
    ruleset_checks,
    ruleset_refs,
    ruleset_rules,
)
from tests.test_kit_clone_paths import CLONE_DIR

REPO_ROOT = Path(__file__).resolve().parent.parent
PATH_A_SUITE = ("e2e_github/test_branch_protection_live.py", "KIT_EMPTY_GITHUB_REPO")
PATH_B_SUITE = ("e2e_github/test_ruleset_live.py", "KIT_EMPTY_TERRAFORM_REPO")
SECRET_SUITE = ("e2e_github/test_first_push_secret_live.py", "KIT_EMPTY_SECRET_REPO")
LIVE_SUITES = [PATH_A_SUITE, PATH_B_SUITE, SECRET_SUITE]
each_live_suite = pytest.mark.parametrize(("suite", "variable"), LIVE_SUITES, ids=["path-a", "path-b", "secret"])

GITHUB_ACTIONS = 15368  # the id of the GitHub App that reports Actions checks

# "Update branch protection" in GitHub's REST reference, read 2026-12-25: these
# four are required, and each may be null.
REQUIRED_FIELDS = {"required_status_checks", "enforce_admins", "required_pull_request_reviews", "restrictions"}


def test_path_a_sends_every_field_github_requires() -> None:
    body = request_body(path_a())
    assert set(body) >= REQUIRED_FIELDS, f"missing: {REQUIRED_FIELDS - set(body)}"
    assert body["restrictions"] is None, "naming people here works on an organization's repo only"
    assert body["required_status_checks"].keys() == {"strict", "checks"}
    assert body["enforce_admins"] is True
    assert body["required_pull_request_reviews"]["required_approving_review_count"] == 1


def test_a_dotted_key_is_refused_as_the_flat_name_gh_makes_of_it() -> None:
    with pytest.raises(AssertionError, match="one flat field name"):
        request_body("gh api x -F required_status_checks.strict=true")


def test_an_array_of_objects_is_read_as_gh_builds_it() -> None:
    """Captured from gh 2.107.0 on a local socket on 2026-12-27 (#94)."""
    block = "gh api x -F 'a[c][][n]=x' -F 'a[c][][id]=1' -F 'a[c][][n]=y' -F 'a[c][][id]=2'"
    assert request_body(block) == {"a": {"c": [{"n": "x", "id": 1}, {"n": "y", "id": 2}]}}


def test_path_a_takes_its_checks_from_github_actions_alone() -> None:
    """In a public repo, code scanning puts a check of its own on a pull request, named for the tool: `checkov` (#94)."""
    assert {app for _, app in path_a_checks()} == {GITHUB_ACTIONS}


def test_path_a_requires_checks_under_the_names_github_gives_them() -> None:
    """A check run from Actions is named for its job, without the workflow's name."""
    jobs = re.findall(r"^    name: (.+)$", SECURITY_SCAN.read_text(encoding="utf-8"), flags=re.MULTILINE)
    assert "checkov" in jobs, jobs
    assert required_checks(), "Path A requires no checks"
    assert set(required_checks()) <= set(jobs)


def test_the_guide_pushes_before_it_protects_main() -> None:
    assert push_step().split() == ["git", "push"]


def blocked_from_reporting(workflow: dict[Any, Any], job: dict[str, Any]) -> list[str]:
    """Every reason GitHub could leave this job's check unreported on a pull request into main."""
    events = workflow[True]  # YAML 1.1 reads the key `on` as a boolean
    if not isinstance(events, dict) or "pull_request" not in events:
        return ["the workflow does not run on pull_request"]
    trigger = events["pull_request"] or {}
    reasons = [f"{key}: {trigger[key]}" for key in ("paths", "paths-ignore", "branches-ignore") if key in trigger]
    if "main" not in trigger.get("branches", ["main"]):
        reasons.append(f"branches: {trigger['branches']}")
    default_types = {"opened", "synchronize", "reopened"}
    if not default_types <= set(trigger.get("types", default_types)):
        reasons.append(f"types: {trigger['types']}")
    if job.get("if", "github.event_name == 'pull_request'") != "github.event_name == 'pull_request'":
        reasons.append(f"if: {job['if']}")
    reasons += [f"{key}: {job[key]}" for key in ("needs", "strategy", "uses") if key in job]
    return reasons


def jobs_named(check: str) -> list[tuple[str, dict[Any, Any], dict[str, Any]]]:
    """Every job in the kit's workflows that GitHub would report under this name."""
    found = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        found += [(path.name, workflow, job) for key, job in workflow["jobs"].items() if job.get("name", key) == check]
    return found


@pytest.mark.parametrize("check", sorted({*required_checks(), *(name for name, _ in ruleset_checks())}))
def test_a_required_check_is_one_job_that_reports_on_every_pull_request(check: str) -> None:
    """GitHub reads no workflow name in a required check, so two jobs with one name would answer for each other."""
    found = jobs_named(check)
    assert len(found) == 1, f"{check!r} names {len(found)} jobs: {[name for name, _, _ in found]}"
    name, workflow, job = found[0]
    assert blocked_from_reporting(workflow, job) == [], f"{name} may not report {check!r}"


@pytest.mark.parametrize(
    ("trigger", "job"),
    [
        ("{paths: ['k8s/**']}", "{}"),
        ("{branches: [release]}", "{}"),
        ("{types: [labeled]}", "{}"),
        ("", "{if: github.actor != 'x'}"),
        ("", "{needs: build}"),
    ],
    ids=["paths", "branches", "types", "if", "needs"],
)
def test_a_job_that_can_go_unreported_is_caught(trigger: str, job: str) -> None:
    workflow = yaml.safe_load(f"on:\n  pull_request: {trigger}\n")
    assert blocked_from_reporting(workflow, yaml.safe_load(job)) != []


def test_the_ruleset_takes_its_checks_from_github_actions_alone() -> None:
    checks = ruleset_checks()
    assert {app for _, app in checks} == {GITHUB_ACTIONS}
    assert len({name for name, _ in checks}) == len(checks), checks


def test_the_ruleset_protects_the_branch_the_workflows_check() -> None:
    assert ruleset_refs() == ["refs/heads/main"]


def test_the_ruleset_asks_for_nothing_a_pull_request_cannot_meet() -> None:
    """With no bypass list, `creation` and `update` lock out everyone, merges included.

    GitHub offers a merge queue only to organizations, and one unsigned commit blocks a pull request
    under `required_signatures`, so the file leaves both commented out.
    """
    assert "bypass_actors" not in RULESET.read_text(encoding="utf-8")
    assert ruleset_rules() == {
        "deletion", "non_fast_forward", "required_linear_history", "pull_request", "required_status_checks"
    }  # fmt: skip


def test_path_b_copies_the_ruleset_names_the_owner_and_applies_it() -> None:
    before, after = path_b()
    in_the_clone = f"{CLONE_DIR}/{RULESET.relative_to(REPO_ROOT)}"
    assert before.splitlines()[-1].split() == ["cp", in_the_clone, "./terraform/"]
    # Without an owner the provider looks for the repo under the signed-in user, never an organization.
    assert "export GITHUB_OWNER=" in after
    assert after.splitlines()[-1] == "(cd terraform && terraform init && terraform apply)"


def test_the_edit_path_b_asks_for_changes_one_line() -> None:
    shipped = RULESET.read_text(encoding="utf-8")
    edited = name_repository(shipped, "my-repo")
    changed = [new for old, new in zip(shipped.splitlines(), edited.splitlines(), strict=True) if old != new]
    assert changed == ['  repository  = "my-repo"']


def test_path_b_names_every_check_the_ruleset_requires() -> None:
    text = START_HERE.read_text(encoding="utf-8")
    sentence = text.split("The ruleset requires ")[1].split("which run on every pull request")[0]
    assert re.findall(r"`([^`]+)`", sentence) == [name for name, _ in ruleset_checks()]


def test_gitleaks_gets_the_license_the_guide_tells_an_organization_to_save() -> None:
    steps = yaml.safe_load(SECURITY_SCAN.read_text(encoding="utf-8"))["jobs"]["gitleaks"]["steps"]
    env = next(step["env"] for step in steps if step.get("uses", "").startswith("gitleaks/gitleaks-action@"))
    assert env["GITLEAKS_LICENSE"] == "${{ secrets.GITLEAKS_LICENSE }}"
    assert "the Actions secret `GITLEAKS_LICENSE`" in " ".join(START_HERE.read_text(encoding="utf-8").split())


def run_live_suite(
    tmp_path: Path, suite: str, gh: str, **env: str
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """A live suite with a stub gh, git and terraform first on PATH, and every call they got."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls"
    calls.touch()
    # Listing this checkout's files is what the suite's imports do; any other git call is logged and fails.
    listing = f'case "$*" in *" ls-files") exec "{shutil.which("git")}" "$@";; esac'
    for tool, before, body in (("gh", ":", gh), ("git", listing, "exit 1"), ("terraform", ":", "exit 1")):
        stub = bin_dir / tool
        stub.write_text(f'#!/bin/sh\n{before}\necho "{tool} $*" >> "{calls}"\n{body}\n', encoding="utf-8")
        stub.chmod(0o755)
    clean = {k: v for k, v in os.environ.items() if k not in [variable for _, variable in LIVE_SUITES]}
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", suite],
        cwd=REPO_ROOT,
        env={**clean, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", **env},
        capture_output=True,
        text=True,
        timeout=60,
    )
    return result, calls.read_text(encoding="utf-8").splitlines()


@each_live_suite
def test_a_live_suite_fails_without_a_repo_named(tmp_path: Path, suite: str, variable: str) -> None:
    result, calls = run_live_suite(tmp_path, suite, "exit 0")
    assert result.returncode == 1, result.stdout + result.stderr
    assert variable in result.stdout
    assert "skipped" not in result.stdout
    assert calls == []


@each_live_suite
@pytest.mark.parametrize(
    ("view", "says"),
    [
        ('{"isEmpty":false,"isPrivate":true,"viewerPermission":"ADMIN"}', "has commits"),
        ('{"isEmpty":true,"isPrivate":true,"viewerPermission":"WRITE"}', "needs admin rights"),
    ],
    ids=["not-empty", "not-admin"],
)
def test_a_live_suite_leaves_a_repo_it_cannot_use_alone(
    tmp_path: Path, view: str, says: str, suite: str, variable: str
) -> None:
    result, calls = run_live_suite(tmp_path, suite, f"echo '{view}'", **{variable: "owner/name"})
    assert result.returncode == 1, result.stdout + result.stderr
    assert says in result.stdout
    assert "skipped" not in result.stdout
    assert calls == ["gh repo view owner/name --json isEmpty,isPrivate,viewerPermission"]
