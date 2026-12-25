# ABOUTME: Follows START_HERE.md through Path B's `terraform apply` on an empty GitHub repo, then opens a pull request there.
# ABOUTME: Needs KIT_EMPTY_TERRAFORM_REPO=owner/name, gh signed in as its admin, git over SSH, jq and terraform; fails without them (#78).

from __future__ import annotations

import json
import time
from collections.abc import Iterator

import pytest

from e2e_github.test_branch_protection_live import (
    CHECKS_TIMEOUT,
    POLL,
    GitHubRepo,
    checks_on,
    named_repo,
    open_layer_3_pull,
    pushed_repo,
)
from tests.kit_branch_protection import RULESET, name_repository, path_b, ruleset_checks, ruleset_rules
from tests.test_kit_empty_repo_install import BIN, BRANCH_PROTECTION, verdicts

VARIABLE = "KIT_EMPTY_TERRAFORM_REPO"
REQUIRED = sorted(name for name, _ in ruleset_checks())


@pytest.fixture(scope="module")
def repo() -> Iterator[GitHubRepo]:
    """The named repo after the guide's Layer 1 section, its push and Path B."""
    slug, private = named_repo(VARIABLE, "terraform")
    copy_step, apply_step = path_b()
    with pushed_repo(slug, private) as made:
        made.ok(copy_step)
        copied = made.clone / "terraform" / RULESET.name
        copied.write_text(name_repository(copied.read_text(encoding="utf-8"), slug.split("/")[1]), encoding="utf-8")
        made.protected = made.run(apply_step, answer="yes\n")
        yield made


def test_terraform_apply_exits_0_and_puts_the_ruleset_on_main(repo: GitHubRepo) -> None:
    assert repo.protected is not None
    assert repo.protected.returncode == 0, repo.protected.stdout + repo.protected.stderr
    live = {rule["type"]: rule for rule in json.loads(repo.ok(f"gh api repos/{repo.slug}/rules/branches/main"))}
    assert set(live) == ruleset_rules()
    contexts = [
        (check["context"], check["integration_id"])
        for check in live["required_status_checks"]["parameters"]["required_status_checks"]
    ]
    assert sorted(contexts) == sorted(ruleset_checks())
    print(f"private: {repo.private}; terraform apply exited 0; main has the rules {sorted(live)}")


def test_evaluate_passes_branch_protection_set_by_the_ruleset_alone(repo: GitHubRepo) -> None:
    classic = repo.run(f"gh api repos/{repo.slug}/branches/main/protection")
    assert classic.returncode != 0 and "HTTP 404" in classic.stderr, classic.stdout + classic.stderr
    report = repo.ok(f"'{BIN / 'evaluate.sh'}'")
    assert verdicts(report, 1)[BRANCH_PROTECTION] == "PASS", report


@pytest.fixture(scope="module")
def required(repo: GitHubRepo) -> list[dict[str, str]]:
    """The checks GitHub calls required on a clean pull request, once all of them have finished."""
    pull = open_layer_3_pull(repo)
    print(pull)
    deadline = time.monotonic() + CHECKS_TIMEOUT
    while True:
        checks = checks_on(repo, pull, "--required")
        done = [check["name"] for check in checks if check["bucket"] != "pending"]
        if set(done) >= set(REQUIRED):
            return checks
        assert time.monotonic() < deadline, f"unfinished after {CHECKS_TIMEOUT}s: {sorted(set(REQUIRED) - set(done))}"
        print(f"{len(done)} of {len(REQUIRED)} required checks done")
        time.sleep(POLL)


def test_a_pull_request_matches_each_required_check_to_the_job_that_ran(
    repo: GitHubRepo, required: list[dict[str, str]]
) -> None:
    assert sorted(check["name"] for check in required) == REQUIRED, required
    for check in required:
        job = json.loads(repo.ok(f"gh api repos/{repo.slug}/actions/jobs/{check['link'].rsplit('/', 1)[1]}"))
        assert job["name"] == check["name"], job
        print(f"{check['name']}: {check['workflow']}, {check['bucket']}, {check['link']}")


def test_every_required_check_passes_on_the_kits_own_files(required: list[dict[str, str]]) -> None:
    assert {check["name"]: check["bucket"] for check in required if check["bucket"] != "pass"} == {}
