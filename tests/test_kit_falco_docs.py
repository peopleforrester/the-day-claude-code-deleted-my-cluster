# ABOUTME: Holds the kit's three Falco install commands to each other, and its documents to the rules its Falco file holds.
# ABOUTME: Offline; e2e/test_kit_falco_rules.py has Falco itself confirm which of those rules load (#67).

from __future__ import annotations

import re
from pathlib import Path

import pytest
from e2e.kit_falco import (
    INSTALLER,
    KIT,
    README,
    RULES,
    START_HERE,
    THREE_LAYERS,
    VALUES,
    falco_install,
    option,
    readme_falco_steps,
    readme_rules,
    rules_in_file,
)

DOCS = [README, START_HERE, INSTALLER]
# Where each document has its reader stand, or the clone path it spells out.
BASES = {README: README.parent, START_HERE: KIT, INSTALLER: KIT}
CLONE = "/tmp/three-layers/guardrails-three-layer/"  # tmp-ok: the clone path START_HERE.md names, only parsed here


@pytest.mark.parametrize("doc", DOCS, ids=lambda doc: doc.name)
def test_every_install_command_loads_the_kits_values_and_rules(doc: Path) -> None:
    argv = falco_install(doc)
    assert option(argv, "-n") == "falco"
    assert option(argv, "--version") == option(falco_install(README), "--version")
    key, _, rules = option(argv, "--set-file").partition("=")
    assert key == f"customRules.{RULES.name.replace('.', chr(92) + '.')}"
    assert BASES[doc] / rules.removeprefix(CLONE) == RULES
    assert BASES[doc] / option(argv, "--values").removeprefix(CLONE) == VALUES


def test_the_readme_steps_hold_the_whole_falco_install() -> None:
    assert readme_falco_steps().splitlines()[0] == "helm repo add falcosecurity https://falcosecurity.github.io/charts"


def test_the_readme_lists_every_rule_and_what_makes_it_live() -> None:
    needs = {"syscall": "live", "k8s_audit": "not live: needs the k8saudit plugin"}
    assert readme_rules() == {name: (priority, needs[source]) for name, (priority, source) in rules_in_file().items()}


def test_three_layers_lists_the_same_rules_as_live_and_not_live() -> None:
    section = THREE_LAYERS.read_text(encoding="utf-8").split("### Falco: catching what admission cannot see\n")[1]
    live, not_live = section.split("\n---\n")[0].split("These three rules are not live after that install.")
    rules = rules_in_file()
    for text, wanted in ((live, "syscall"), (not_live, "k8s_audit")):
        listed = dict(re.findall(r"^- `([^`]+)` \(([A-Z]+)\)", text, re.M))
        assert listed == {name: priority for name, (priority, source) in rules.items() if source == wanted}


def test_the_values_file_carries_no_rules_of_its_own() -> None:
    """Rules in both places would leave two copies to keep the same, and --set-file would win."""
    values = VALUES.read_text(encoding="utf-8")
    assert not re.search(r"^customRules:", values, re.M)
    assert "k8s_audit_rules.yaml" not in values
