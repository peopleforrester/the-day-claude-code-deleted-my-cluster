# ABOUTME: Reads the kit's Falco install command and its lists of live rules out of the documents, for the tests that run them.
# ABOUTME: Shared by tests/, e2e/ and e2e_rootful/, so all three hold the kit to the words a reader follows (#67).

from __future__ import annotations

import re
import shlex
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
KIT = REPO_ROOT / "guardrails-three-layer"
LAYER_2 = KIT / "layer-2-kubernetes"
README = LAYER_2 / "README.md"
START_HERE = KIT / "START_HERE.md"
INSTALLER = KIT / "bin" / "install-layer-2.sh"
THREE_LAYERS = KIT / "three-layers.md"
VALUES = LAYER_2 / "falco" / "values.yaml"
RULES = LAYER_2 / "falco" / "falco-rules-ai-agent.yaml"

HELM_FALCO = re.compile(r"helm (?:upgrade --install|install) falco falcosecurity/falco ")
# Turns Falco's kernel probe off. The E2E suite's hosts run rootless podman, where the probe cannot
# load and Falco exits. Falco then sees no system calls, so no rule fires: e2e_rootful/ keeps the probe.
PROBE_OFF = " --set 'extra.args={-o,engine.kind=nodriver}'"


def shell_lines(text: str) -> list[str]:
    """The lines of a document with each backslash continuation joined."""
    return [line.strip() for line in text.replace("\\\n", " ").splitlines()]


def falco_install(doc: Path) -> list[str]:
    """The one Falco `helm` install command a document gives, as an argument list."""
    commands = [line for line in shell_lines(doc.read_text(encoding="utf-8")) if HELM_FALCO.match(line)]
    assert len(commands) == 1, f"{doc.name} has {len(commands)} Falco install commands, expected one"
    return shlex.split(commands[0])


def option(argv: list[str], name: str) -> str:
    assert argv.count(name) == 1, f"{name} is in this command {argv.count(name)} times: {shlex.join(argv)}"
    return argv[argv.index(name) + 1]


def chart_version() -> str:
    return option(falco_install(README), "--version")


def with_helm_options(script: str, extra: str) -> str:
    """A script with `extra` added to the end of its Falco install command."""
    lines = shell_lines(script)
    assert sum(bool(HELM_FALCO.match(line)) for line in lines) == 1, script
    return "\n".join(line + extra if HELM_FALCO.match(line) else line for line in lines)


def readme_falco_steps() -> str:
    """The Falco lines of the README's install block, as a script to run from its directory."""
    block = re.search(r"\*\*1\. Install Kyverno and Falco:\*\*\n\n```bash\n(.*?)```", README.read_text(encoding="utf-8"), re.S)
    assert block, "the README's install block has moved"
    steps = [line for line in shell_lines(block.group(1)) if "falco" in line]
    assert [step.split()[:2] for step in steps] == [["helm", "repo"], ["helm", "upgrade"], ["kubectl", "-n"]], steps
    return "\n".join(steps)


def helm_env(env: dict[str, str], workdir: Path) -> dict[str, str]:
    """`env` with Helm's repository list, cache and plugins under the test's own directory.

    Even with `--repo`, Helm reads every repository its user has listed, and stops at one with no cached index.
    """
    homes = {f"HELM_{kind}_HOME": str(workdir / "helm" / kind.lower()) for kind in ("CONFIG", "CACHE", "DATA")}
    return {**env, **homes}


def rules_in_file() -> dict[str, tuple[str, str]]:
    """Each rule in the kit's file, with its priority and its event source."""
    found = {}
    for block in re.split(r"^- rule: ", RULES.read_text(encoding="utf-8"), flags=re.M)[1:]:
        name = block.splitlines()[0].strip()
        priority = re.search(r"^  priority: (\w+)$", block, re.M)
        source = re.search(r"^  source: (\w+)$", block, re.M)
        assert priority, f"{name} has no priority"
        found[name] = (priority.group(1), source.group(1) if source else "syscall")
    return found


def readme_rules() -> dict[str, tuple[str, str]]:
    """Each rule in the README's table, with its priority and what the table says of it."""
    section = README.read_text(encoding="utf-8").split("## Which of the kit's Falco rules are live\n")[1].split("\n## ")[0]
    rows = re.findall(r"^\| ([^|]+?) \| ([A-Z]+) \| ([^|]+?) \|$", section, re.M)
    return {name: (priority, state) for name, priority, state in rows}
