# ABOUTME: Reads START_HERE.md's branch protection section: the push before it, Path A's command and its JSON, Path B's commands and ruleset.
# ABOUTME: Shared by tests/ and e2e_github/, so both hold the kit to the words a reader follows (#70, #78).

from __future__ import annotations

import re
import shlex
from typing import Any

from tests.test_kit_clone_paths import KIT

START_HERE = KIT / "START_HERE.md"
WORKFLOWS = KIT / "layer-1-git-ci" / ".github" / "workflows"
SECURITY_SCAN = WORKFLOWS / "security-scan.yml"
RULESET = KIT / "layer-1-git-ci" / "terraform" / "branch-protection.tf"

SECTION = "Minute 20–25: Layer 1 server-side"
PATH_A = "**Path A, gh CLI (no IaC):**"
PATH_B = "**Path B, Terraform:**"
# The one step of Path B that is an edit, written as a comment between commands.
EDIT_STEP = "# edit the repository name in that file, without the owner, then:\n"
REPOSITORY = re.compile(r'^(  repository +=) "[^"]*"$', flags=re.MULTILINE)

# gh reads `key[subkey]` and `key[]` as nesting. Anything else in a key, a dot
# included, is part of one flat name.
KEY = re.compile(r"(\w+)((?:\[\w*\])*)")
LITERALS = {"true": True, "false": False, "null": None}


def _section() -> str:
    text = START_HERE.read_text(encoding="utf-8")
    found = [s for s in re.split(r"^## ", text, flags=re.MULTILINE) if s.startswith(SECTION)]
    assert len(found) == 1, f"START_HERE.md has {len(found)} sections headed {SECTION!r}"
    return found[0]


def _first_block(text: str) -> str:
    match = re.search(r"^```bash\n(.*?)^```", text, flags=re.MULTILINE | re.DOTALL)
    assert match, "no bash block found"
    return match[1]


def push_step() -> str:
    """What the guide runs before either path."""
    return _first_block(_section().split(PATH_A)[0])


def path_a() -> str:
    """Path A's whole bash block, as a reader pastes it."""
    parts = _section().split(PATH_A)
    assert len(parts) == 2, f"START_HERE.md has {len(parts) - 1} headings {PATH_A!r}"
    return _first_block(parts[1])


def path_b() -> tuple[str, str]:
    """Path B's commands before the edit it asks for, and those after it."""
    parts = _section().split(PATH_B)
    assert len(parts) == 2, f"START_HERE.md has {len(parts) - 1} headings {PATH_B!r}"
    steps = _first_block(parts[1]).split(EDIT_STEP)
    assert len(steps) == 2, f"Path B says {EDIT_STEP!r} {len(steps) - 1} times"
    return steps[0], steps[1]


def name_repository(ruleset: str, name: str) -> str:
    """The Terraform file after the edit Path B asks for, and no other."""
    edited, count = REPOSITORY.subn(rf'\1 "{name}"', ruleset)
    assert count == 1, f"{count} repository lines in {RULESET.name}"
    return edited


def _live_hcl() -> str:
    """The Terraform file without its comments."""
    return re.sub(r"^\s*#.*\n", "", RULESET.read_text(encoding="utf-8"), flags=re.MULTILINE)


def ruleset_checks() -> list[tuple[str, int]]:
    """Each check the ruleset requires, with the id of the GitHub App that must report it."""
    blocks = re.findall(r"required_check \{(.*?)\}", _live_hcl(), flags=re.DOTALL)
    found = [
        re.fullmatch(r'\s*context\s+= "([^"]+)"\s+integration_id = (\d+)\s*', block) for block in blocks
    ]
    assert found and all(found), f"a required_check is not a context and an integration_id: {blocks}"
    return [(match[1], int(match[2])) for match in found if match]


def ruleset_rules() -> set[str]:
    """The name of every setting and block directly inside the ruleset's rules."""
    inside = _live_hcl().split("\n  rules {\n")[1].split("\n  }\n")[0]
    return set(re.findall(r"^    (\w+)(?: +=| \{)", inside, flags=re.MULTILINE))


def ruleset_refs() -> list[str]:
    match = re.search(r"include = \[(.*?)\]", _live_hcl())
    assert match, "the ruleset includes no refs"
    return re.findall(r'"([^"]+)"', match[1])


def _set(body: dict[str, Any], key: str, value: Any) -> None:
    match = KEY.fullmatch(key)
    assert match, f"gh sends {key!r} as one flat field name; nesting is written key[subkey]"
    path = [match[1], *re.findall(r"\[(\w*)\]", match[2])]
    if path[-1] == "":
        path.pop()
        assert "" not in path, f"an array of objects is not read here: {key}"
        *parents, last = path
        for name in parents:
            body = body.setdefault(name, {})
        body.setdefault(last, []).append(value)
        return
    assert "" not in path, f"an array of objects is not read here: {key}"
    *parents, last = path
    for name in parents:
        body = body.setdefault(name, {})
    assert last not in body, f"{key} is given twice"
    body[last] = value


def request_body(block: str) -> dict[str, Any]:
    """The JSON body `gh api` builds from the block's -F fields."""
    words = shlex.split(block.replace("\\\n", " "), comments=True)
    fields = [words[i + 1] for i, word in enumerate(words) if word == "-F"]
    assert fields, "Path A sends no -F fields"
    body: dict[str, Any] = {}
    for field in fields:
        key, value = field.split("=", 1)
        _set(body, key, LITERALS.get(value, int(value) if value.isdigit() else value))
    return body


def required_checks() -> list[str]:
    return request_body(path_a())["required_status_checks"]["contexts"]
