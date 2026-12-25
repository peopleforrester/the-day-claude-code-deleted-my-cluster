# ABOUTME: Runs START_HERE.md's own Layer 1 and Layer 3 commands, in order, in a repo made with `git init` (#65).
# ABOUTME: Holds the verify step to the refusal it promises and evaluate.sh to the scores the guide quotes.

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path

import pytest

from tests.test_kit_clone_paths import CLONE_DIR, KIT, REPO_ROOT
from tests.test_layer3_cluster_guard import _verdict

START_HERE = KIT / "START_HERE.md"
THREE_LAYERS = KIT / "three-layers.md"
KIT_README = KIT / "README.md"
LAYER_1_README = KIT / "layer-1-git-ci" / "README.md"
BIN = KIT / "bin"

LAYER_1_HEADING = "Minute 5–20, Layer 1:"
LAYER_3_HEADING = "Minute 25–30, Layer 3:"

# Everything the documented commands, the kit's scripts and its git hooks run.
# PATH holds these and nothing else, so whether pre-commit is on it is the
# test's choice, and no gh or kubectl of the host's can change a score.
TOOLS = (
    "awk", "bash", "cat", "chmod", "cp", "dirname", "env", "file", "find", "git",
    "grep", "head", "jq", "ls", "mkdir", "tr", "wc",
)  # fmt: skip

BRANCH_PROTECTION = "branch protection active on main"
USER_SETTINGS = "~/.claude/settings.json exists"
PRE_COMMIT_CHECK = "pre-commit framework installed"

# What each step of the Layer 1 rollout looks like, in START_HERE.md and in what install-layer-1.sh prints.
ROLLOUT_STEP = re.compile(
    r"""^\s*(?P<commit>git\ commit\ -m\ "\w+:\ add\ Layer\ 1)
      | ^\s*(?P<push>git\ push)$
      | (?P<protect>branches/main/protection|terraform/branch-protection\.tf)
      | (?P<open_pull_request>\bOpen\ a\ PR\b)""",
    flags=re.MULTILINE | re.VERBOSE,
)

# What a reader whose main is protected does with the Layer 3 commit, in START_HERE.md and in install-layer-3.sh.
LAYER_3_PUSH = re.compile(r"If (?:the )?branch protection (?:above )?is on, (push this commit on a branch[^,.]*)[,.]")

# A bare repo's update hook that refuses what GitHub's branch protection refuses: a direct push to main.
PROTECT_MAIN = """#!/bin/sh
[ "$1" != refs/heads/main ] || { echo "main is protected" >&2; exit 1; }
"""


@dataclass(frozen=True)
class Command:
    text: str
    refusal: str | None  # what the document says stderr shows, when it says to expect a refusal


def commands(block: str) -> list[Command]:
    """The commands in a shell block, one a line, each with the refusal its `# expect:` line names."""
    found: list[Command] = []
    for line in block.splitlines():
        line = line.strip()
        if line.startswith("# expect: "):
            found[-1] = Command(found[-1].text, line.removeprefix("# expect: "))
        elif line and not line.startswith("#"):
            assert not line.endswith("\\"), f"a continued line is not one command: {line}"
            found.append(Command(line, None))
    return found


def documented(doc: Path, heading: str) -> list[Command]:
    """Every command in the bash blocks of the section whose heading starts with `heading`."""
    text = doc.read_text(encoding="utf-8")
    sections = [s for s in re.split(r"^## ", text, flags=re.MULTILINE) if s.startswith(heading)]
    assert len(sections) == 1, f"{doc.name} has {len(sections)} sections headed {heading!r}"
    blocks = re.findall(r"^```bash\n(.*?)^```", sections[0], flags=re.MULTILINE | re.DOTALL)
    found = [command for block in blocks for command in commands(block)]
    assert found, f"{doc.name} has no commands under {heading!r}"
    return found


def verify_step(found: list[Command]) -> list[Command]:
    """The commands from writing the bad file to removing it."""
    refused = [i for i, command in enumerate(found) if command.refusal]
    assert len(refused) == 1, f"expected one refused command, got {refused} in {found}"
    return found[refused[0] - 2 : refused[0] + 2]


class Shell:
    """An empty repo and a shell environment that is the same on every host."""

    def __init__(self, tmp_path: Path, *, pre_commit: bool) -> None:
        self.repo = tmp_path / "repo"
        self.home = tmp_path / "home"
        bindir = tmp_path / "bin"
        for directory in (self.repo, self.home, bindir):
            directory.mkdir()
        for tool in TOOLS:
            found = shutil.which(tool)
            assert found is not None, f"{tool} is required on PATH to run the kit install tests"
            (bindir / tool).symlink_to(found)
        if pre_commit:
            real = Path(sys.executable).parent / "pre-commit"
            assert real.exists(), f"{real} is missing: run `uv sync` for the pinned pre-commit"
            (bindir / "pre-commit").symlink_to(real)
        (self.home / ".gitconfig").write_text("[user]\n\tname = Reader\n\temail = reader@example.com\n")
        self.env = {
            "PATH": str(bindir),
            "HOME": str(self.home),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CEILING_DIRECTORIES": str(tmp_path),
            "LC_ALL": "C",
        }
        self.ok("git init")

    def run(self, command: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(Path(self.env["PATH"]) / "bash"), "-c", command],
            cwd=self.repo,
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def ok(self, command: str) -> str:
        result = self.run(command)
        assert result.returncode == 0, f"$ {command}\n{result.stdout}{result.stderr}"
        return result.stdout

    def refs(self) -> str:
        return self.ok("git for-each-ref")

    def follow(self, found: list[Command]) -> None:
        """Run documented commands in order; one with a refusal must fail with it and commit nothing."""
        for command in found:
            text = command.text.replace(CLONE_DIR, str(REPO_ROOT))
            if command.refusal is None:
                self.ok(text)
                continue
            before = self.refs()
            result = self.run(text)
            assert result.returncode != 0, f"$ {text}\nwas not refused"
            assert any(
                line.startswith(command.refusal) for line in result.stderr.splitlines()
            ), f"expected {command.refusal!r} in:\n{result.stderr}"
            assert self.refs() == before, f"$ {text}\nmade a commit"

    def evaluate(self) -> str:
        return self.ok(f"'{BIN / 'evaluate.sh'}'")


def verdicts(report: str, layer: int) -> dict[str, str]:
    """Each check under a layer's heading in evaluate.sh's report, with its mark."""
    section = re.split(r"^=== ", report, flags=re.MULTILINE)[layer]
    assert section.startswith(f"Layer {layer} "), section
    return dict(re.findall(r"^  (\S.*?) +\[ *(PASS|MISS|\?) *\]", section, flags=re.MULTILINE))


def scores(report: str) -> dict[int, str]:
    """The summary's score for each layer, as `n / m`."""
    found = re.findall(r"^  Layer (\d) \(.*?\) +(\d+ / \d+)$", report, flags=re.MULTILINE)
    return {int(layer): score for layer, score in found if layer != "2"}


def quoted_scores() -> tuple[dict[int, str], dict[int, str]]:
    """The before and after scores in START_HERE.md's table."""
    rows = re.findall(
        r"^\| Layer (\d) \(.*?\) \| (\d+ / \d+) \| (\d+ / \d+) \|$",
        START_HERE.read_text(encoding="utf-8"),
        flags=re.MULTILINE,
    )
    assert [row[0] for row in rows] == ["1", "3"], f"START_HERE.md quotes scores for {rows}"
    return {int(r[0]): r[1] for r in rows}, {int(r[0]): r[2] for r in rows}


def one_lower(score: str) -> str:
    passed, total = score.split(" / ")
    return f"{int(passed) - 1} / {total}"


def expected(quoted: dict[int, str], *, pre_commit: bool) -> dict[int, str]:
    """The guide's scores, with Layer 1 one lower where pre-commit is missing, as the guide says."""
    return quoted if pre_commit else {1: one_lower(quoted[1]), 3: quoted[3]}


def assert_only_the_named_checks_are_open(report: str, *, pre_commit: bool) -> None:
    open_1 = {label for label, mark in verdicts(report, 1).items() if mark != "PASS"}
    open_3 = {label for label, mark in verdicts(report, 3).items() if mark != "PASS"}
    assert open_1 == {BRANCH_PROTECTION} | (set() if pre_commit else {PRE_COMMIT_CHECK}), report
    assert open_3 == {USER_SETTINGS}, report


with_and_without_pre_commit = pytest.mark.parametrize(
    "pre_commit", [True, False], ids=["with-pre-commit", "without-pre-commit"]
)


@with_and_without_pre_commit
def test_start_here_installs_layers_1_and_3_in_an_empty_repo(tmp_path: Path, pre_commit: bool) -> None:
    layer_1 = documented(START_HERE, LAYER_1_HEADING)
    layer_3 = documented(START_HERE, LAYER_3_HEADING)
    assert any(c.text.startswith("git commit") for c in layer_3), "Layer 3 documents no commit"
    verify_step(layer_1)  # the refused commit is there to be run
    before, after = quoted_scores()

    shell = Shell(tmp_path, pre_commit=pre_commit)
    assert scores(shell.evaluate()) == expected(before, pre_commit=pre_commit)
    shell.follow(layer_1)
    shell.follow(layer_3)

    assert shell.ok("git status --porcelain") == "", "the documented commits leave files behind"
    report = shell.evaluate()
    assert_only_the_named_checks_are_open(report, pre_commit=pre_commit)
    assert scores(report) == expected(after, pre_commit=pre_commit)


def test_start_here_names_the_two_checks_the_kit_cannot_pass() -> None:
    after = START_HERE.read_text(encoding="utf-8").split("\n## After rollout\n")[1]
    bullets = {
        match[1]: match[2]
        for match in re.finditer(r"^- \*\*`(.+?)`\*\*(.*(?:\n  .*)*)", after, flags=re.MULTILINE)
    }
    assert set(bullets) == {BRANCH_PROTECTION, USER_SETTINGS}
    assert "GitHub" in bullets[BRANCH_PROTECTION]
    assert "user-level" in bullets[USER_SETTINGS]


def assert_layers_1_and_3_refuse(tmp_path: Path, command: str) -> None:
    """Layer 1 refuses a commit with `command` on a staged line, and Layer 3 denies the Claude Code call."""
    program = command.split()[0]
    shell = Shell(tmp_path, pre_commit=False)
    shell.follow(documented(START_HERE, LAYER_1_HEADING))
    (shell.repo / "recover.sh").write_text(f"{command}\n")
    shell.ok("git add recover.sh")
    before = shell.refs()
    result = shell.run("git commit -m 'feat: recover the cluster'")
    assert result.returncode != 0, "Layer 1 let the commit through"
    assert f"x BLOCKED: Destructive pattern in recover.sh: {program}" in result.stderr
    assert shell.refs() == before
    assert _verdict(command) == "deny", "Layer 3 let the call through"


def destructive_commands(paragraph: str) -> list[str]:
    return re.findall(r"`((?:etcd|kubeadm)[^`]*)`", paragraph)


@pytest.mark.parametrize(
    ("doc", "command"),
    [(START_HERE, "etcd --force-new-cluster"), (THREE_LAYERS, "kubeadm reset")],
    ids=["START_HERE", "three-layers"],
)
def test_the_closing_paragraph_names_only_the_layers_that_refuse_its_command(
    tmp_path: Path, doc: Path, command: str
) -> None:
    closing = doc.read_text(encoding="utf-8").strip().split("\n\n")[-1]
    assert destructive_commands(closing) == [command]
    assert_layers_1_and_3_refuse(tmp_path, command)

    assert set(re.findall(r"\bLayer (\d)", closing)) == {"1", "3"}, closing
    assert "layers" not in closing, f"a count of layers claims more than the two shown: {closing}"


@pytest.mark.parametrize("command", ["kubeadm reset", "etcd --force-new-cluster"])
def test_the_kit_readme_says_what_each_layer_does_to_the_incident_commands(tmp_path: Path, command: str) -> None:
    incident = KIT_README.read_text(encoding="utf-8").split("\n## The incident that forced this repo to exist\n")[1]
    closing = " ".join(incident.split("\n---\n")[0].strip().split("\n\n")[-1].split())
    assert command in destructive_commands(closing)
    assert_layers_1_and_3_refuse(tmp_path, command)

    said = {match[1]: match[0] for match in re.finditer(r"\bLayer (\d)[^.]*\.", closing)}
    assert set(said) == {"1", "2", "3"}, closing
    assert "refuses a commit" in said["1"]
    assert "denies the call before the command runs" in said["3"]
    # Falco's rules for both commands match a spawned process, so the command is already running.
    assert "alert once the process has started" in said["2"]
    assert closing.count("before the command") == 1, f"only Layer 3 acts before the command runs: {closing}"


def test_every_layer_1_verify_step_is_the_one_start_here_gives(tmp_path: Path) -> None:
    step = verify_step(documented(START_HERE, LAYER_1_HEADING))
    assert documented(LAYER_1_README, "Verify") == step

    shell = Shell(tmp_path, pre_commit=False)
    printed = shell.ok(f"'{BIN / 'install-layer-1.sh'}'")
    printed = printed.split("Verify with:\n")[1].split("\n\n")[0]
    assert commands(printed) == step


def rollout_order(text: str) -> list[str | None]:
    """The rollout steps in the order the text gives them, with a step's own repeats counted once."""
    return [step for step, _ in groupby(match.lastgroup for match in ROLLOUT_STEP.finditer(text))]


def test_install_layer_1_prints_the_steps_in_the_order_start_here_gives(tmp_path: Path) -> None:
    text = START_HERE.read_text(encoding="utf-8")
    guide = text[text.index(f"## {LAYER_1_HEADING}") : text.index(f"## {LAYER_3_HEADING}")]
    assert rollout_order(guide) == ["commit", "push", "protect", "open_pull_request"]

    printed = Shell(tmp_path, pre_commit=False).ok(f"'{BIN / 'install-layer-1.sh'}'")
    assert rollout_order(printed) == rollout_order(guide), printed


def test_install_layer_3_says_what_start_here_says_to_do_when_main_is_protected(tmp_path: Path) -> None:
    text = START_HERE.read_text(encoding="utf-8")
    section = text[text.index(f"## {LAYER_3_HEADING}") : text.index("## Later this week")]
    guide = LAYER_3_PUSH.findall(" ".join(section.split()))
    assert guide == ["push this commit on a branch and open a pull request"]

    printed = Shell(tmp_path, pre_commit=False).ok(f"'{BIN / 'install-layer-3.sh'}'")
    assert LAYER_3_PUSH.findall(" ".join(printed.split())) == guide, printed


def test_the_push_install_layer_3_prints_works_once_main_is_protected(tmp_path: Path) -> None:
    shell = Shell(tmp_path, pre_commit=False)
    remote = tmp_path / "remote.git"
    shell.ok(f"git init --bare '{remote}' && git remote add origin '{remote}'")
    shell.ok("git commit --allow-empty -m 'chore: start' && git branch -M main && git push -u origin main")
    hook = remote / "hooks" / "update"
    hook.write_text(PROTECT_MAIN)
    hook.chmod(0o755)

    printed = shell.ok(f"'{BIN / 'install-layer-3.sh'}'")
    steps = [c for c in commands(printed.split(") Commit ")[1]) if c.text.startswith(("git ", "gh "))]
    assert steps[-1].text.startswith("gh pr create"), printed
    shell.follow(steps[:-1])

    branch = shell.ok("git branch --show-current").strip()
    assert branch != "main"
    pushed = shell.ok(f"git diff --name-only origin/main origin/{branch}").splitlines()
    assert {"CLAUDE.md", ".claude/settings.json"} <= set(pushed), pushed

    # The same commit pushed to main is refused, so the branch is what makes the push work.
    direct = shell.run("git push origin HEAD:main")
    assert direct.returncode != 0
    assert "main is protected" in direct.stderr


@with_and_without_pre_commit
def test_the_install_scripts_give_the_same_scores(tmp_path: Path, pre_commit: bool) -> None:
    shell = Shell(tmp_path, pre_commit=pre_commit)
    for script in ("install-layer-1.sh", "install-layer-3.sh"):
        printed = shell.ok(f"'{BIN / script}'")
        closing = commands(printed.split(") Commit ")[1])
        shell.follow([c for c in closing if c.text.startswith(("git add ", "git commit "))])
    assert shell.ok("git status --porcelain") == "", "the printed commits leave files behind"
    shell.follow(verify_step(documented(START_HERE, LAYER_1_HEADING)))

    report = shell.evaluate()
    assert_only_the_named_checks_are_open(report, pre_commit=pre_commit)
    assert scores(report) == expected(quoted_scores()[1], pre_commit=pre_commit)
