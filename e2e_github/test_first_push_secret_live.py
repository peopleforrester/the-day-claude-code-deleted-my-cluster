# ABOUTME: Follows START_HERE.md's Layer 1 on an empty GitHub repo with a secret committed and removed before the first push to main.
# ABOUTME: Needs KIT_EMPTY_SECRET_REPO=owner/name, gh signed in as its admin, git over SSH and jq; fails without them (#91).

from __future__ import annotations

from collections.abc import Iterator

import pytest

from e2e.test_kit_gitleaks_live import LEAK, RULE, SECRET
from e2e_github.test_branch_protection_live import GitHubRepo, finished_log, first_push_scans, named_repo, pushed_repo

VARIABLE = "KIT_EMPTY_SECRET_REPO"
LEAKY_FILE = "settings.ini"


def commit_and_remove_the_secret(repo: GitHubRepo) -> None:
    (repo.clone / LEAKY_FILE).write_text(LEAK, encoding="utf-8")
    repo.ok(f"git add {LEAKY_FILE} && git commit --quiet -m 'feat: add settings'")
    repo.ok(f"git rm --quiet {LEAKY_FILE} && git commit --quiet -m 'fix: remove settings'")


@pytest.fixture(scope="module")
def repo() -> Iterator[GitHubRepo]:
    """The named repo after a first push whose last commit no longer holds the secret an earlier one does."""
    slug, private = named_repo(VARIABLE)
    with pushed_repo(slug, private, before_push=commit_and_remove_the_secret) as made:
        yield made


def test_gitleaks_fails_a_first_push_with_a_secret_in_its_history(repo: GitHubRepo) -> None:
    leaky = repo.ok("git rev-parse origin/main~1").strip()
    job = first_push_scans(repo)["gitleaks"]
    assert job["conclusion"] == "failure", job
    log = finished_log(repo, job)
    assert RULE in log and leaky in log and "leaks found: 1" in log, log
    assert SECRET not in log, "the job's log prints the secret"
    print(f"gitleaks named {RULE} in {leaky}: {job['html_url']}")
