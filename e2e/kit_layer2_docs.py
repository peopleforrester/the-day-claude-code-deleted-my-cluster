# ABOUTME: Reads the kit's Layer 2 versions, install, audit, enforce and verify steps out of its documents, for the tests that run them.
# ABOUTME: Shared by tests/, e2e/ and e2e_rootful/. The versions are written in the documents and nowhere else but the node image (#68).

from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

from e2e.kit_falco import KIT, README, START_HERE, shell_lines

CLONE_DIR = "/tmp/three-layers"  # tmp-ok: the clone path START_HERE.md names, replaced before anything runs
LAYER_2_IN_CLONE = f"{CLONE_DIR}/{KIT.name}/layer-2-kubernetes/"
LAYER_2_HEADINGS = {README: "Install", START_HERE: "Later this week: Layer 2"}
PHASES = ("install", "apply", "watch", "enforce")
TRIP = "A Falco rule fires"  # the one verify step that needs Falco's kernel probe


class Versions(NamedTuple):
    kubernetes: str
    kyverno: str
    kyverno_chart: str
    falco: str
    falco_chart: str


def versions(doc: Path) -> Versions:
    """The one sentence in which a document names what the kit is tested on."""
    number = r"(\d+\.\d+\.\d+)"
    sentence = rf"Tested on Kubernetes {number}, with Kyverno {number} \(chart {number}\) and Falco {number} \(chart {number}\)\."
    found = re.findall(sentence, " ".join(doc.read_text(encoding="utf-8").split()))
    assert len(found) == 1, f"{doc.name} names its tested versions {len(found)} times, expected once"
    return Versions(*found[0])


def section(doc: Path, heading: str) -> str:
    found = [part for part in re.split(r"^## ", doc.read_text(encoding="utf-8"), flags=re.M) if part.startswith(f"{heading}\n")]
    assert len(found) == 1, f"{doc.name} has {len(found)} sections headed {heading!r}"
    return found[0]


def bash_blocks(text: str) -> list[str]:
    return re.findall(r"^```bash\n(.*?)^```$", text, re.M | re.S)


def phases(doc: Path) -> dict[str, str]:
    """A document's four Layer 2 blocks, in the order a reader runs them."""
    blocks = bash_blocks(section(doc, LAYER_2_HEADINGS[doc]))
    assert len(blocks) == len(PHASES), f"{doc.name} has {len(blocks)} Layer 2 blocks, expected {PHASES}"
    return dict(zip(PHASES, blocks, strict=True))


def commands(script: str) -> list[str]:
    """The commands of a script, one to an item, with their spacing and the clone path taken out."""
    lines = (" ".join(line.split()) for line in shell_lines(script))
    return [line.replace(LAYER_2_IN_CLONE, "") for line in lines if line and not line.startswith("#")]


def readme_kyverno_steps() -> str:
    """The Kyverno lines of the README's install block, as a script."""
    return "\n".join(line for line in commands(phases(README)["install"]) if "kyverno" in line)


class Mode(NamedTuple):
    quote: str
    says: str


class Step(NamedTuple):
    title: str
    script: str
    audit: Mode
    enforce: Mode


def verify_steps() -> dict[str, Step]:
    """The README's verify steps by title: a script, and for each mode the text it quotes and what it says of it."""
    steps = {}
    for number, part in enumerate(section(README, "Verify").split("\n### ")[1:], start=1):
        title = part.splitlines()[0].removeprefix(f"{number}. ")
        assert title != part.splitlines()[0], f"verify step {number} is headed {title!r}"
        [script] = bash_blocks(part)
        modes = []
        for mode in ("Audit", "Enforce"):
            found = re.findall(rf"^- \*\*{mode} mode:\*\* `([^`]+)`\n((?:  .+\n)+)", part, re.M)
            assert len(found) == 1, f"{title!r} does not say once what {mode.lower()} mode shows"
            modes.append(Mode(found[0][0], " ".join(found[0][1].split())))
        steps[title] = Step(title, script, *modes)
    return steps
