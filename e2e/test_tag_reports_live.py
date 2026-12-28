# ABOUTME: Checks each delivery tag in AGENTS.md was reported on the live registry issue its row names.
# ABOUTME: Needs gh with read access to conference-knowledge and conference-management; fails, never skips, without it.

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ROW = re.compile(
    r"^\| `(?P<tag>delivered/[^`]+)` \|.*\| `(?P<repo>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)#(?P<number>[0-9]+)` \|$"
)
# Where a tag is reported: the repo that holds events/registry.yaml, and the one that did until 2026-12-04.
REGISTRY_REPOS = ("peopleforrester/conference-management", "peopleforrester/conference-knowledge")


def reported_tags() -> list[dict[str, str]]:
    """Tag, issue repo and issue number for each row of AGENTS.md's 'Tags so far' table."""
    text = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    start = text.index("### Tags so far")
    return [m.groupdict() for line in text[start:].splitlines() if (m := ROW.match(line.strip()))]


def gh_api(path: str, *args: str) -> str:
    """The body GitHub's REST API returns for a path, read through gh."""
    result = subprocess.run(["gh", "api", path, *args], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, (
        f"gh could not read {path}: {result.stderr.strip() or result.stdout.strip()}. "
        "This suite needs the network and gh signed in with read access to "
        "conference-knowledge and conference-management."
    )
    return result.stdout


def issue_text(repo: str, number: str) -> str:
    """The body and every comment of a GitHub issue, wherever it has been transferred.

    conference-knowledge#205 moved to conference-management with the registry
    (#95). The REST API redirects the old issue's address and `gh issue view`
    does not. The old comments address does not redirect either, so the
    comments are read from the address the issue itself gives.
    """
    issue = json.loads(gh_api(f"repos/{repo}/issues/{number}"))
    comments = gh_api(issue["comments_url"].removeprefix("https://api.github.com/"), "--paginate", "--jq", ".[].body")
    return f"{issue['body']}\n{comments}"


def test_every_delivery_tag_is_named_on_its_registry_issue() -> None:
    """The issue each row cites asks for that tag, under its event id, to be recorded (#9, #32).

    conference-management records delivered_tag from that request, so a row
    citing an issue that never mentions the tag has not been reported.
    """
    assert shutil.which("gh"), "gh is not on PATH; this suite reads the registry issues through it."
    rows = reported_tags()
    assert len(rows) >= 3, f"AGENTS.md's 'Tags so far' lists {len(rows)} reported tags, expected Atlanta, Portland and SREday Austin"
    texts: dict[tuple[str, str], str] = {}
    for row in rows:
        assert row["repo"] in REGISTRY_REPOS, row
        key = (row["repo"], row["number"])
        if key not in texts:
            texts[key] = issue_text(*key)
        event_id = row["tag"].removeprefix("delivered/")
        text = texts[key]
        where = f"{row['repo']}#{row['number']}"
        assert row["tag"] in text, f"{where} never names {row['tag']}"
        assert re.search(rf"(?<![\w/-]){re.escape(event_id)}(?![\w-])", text), (
            f"{where} never names the event id {event_id}"
        )
