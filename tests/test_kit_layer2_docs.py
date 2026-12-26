# ABOUTME: Holds the kit's Layer 2 documents and scripts to one set of versions, one set of commands and the modes its policies have.
# ABOUTME: Offline; e2e/test_kit_layer2_live.py runs those commands on an empty cluster (#68).

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
from e2e.kit_cluster import NODE_IMAGE
from e2e.kit_falco import INSTALLER, KIT, README, START_HERE, option, shell_lines
from e2e.kit_layer2_docs import (
    LAYER_2_IN_CLONE,
    PHASES,
    TRIP,
    commands,
    phases,
    readme_kyverno_steps,
    verify_steps,
    versions,
)

EVALUATE = KIT / "bin" / "evaluate.sh"
POLICY_CHECK = KIT / "layer-1-git-ci" / ".github" / "workflows" / "policy-check.yml"
DOCS = [README, START_HERE, INSTALLER]
VERSIONS = versions(README)
CHARTS = {"kyverno/kyverno": VERSIONS.kyverno_chart, "falcosecurity/falco": VERSIONS.falco_chart}


def by_name(path: Path) -> str:
    return path.name


def chart_commands(path: Path) -> list[list[str]]:
    """Every `helm` command in a file that puts a chart on a cluster."""
    lines = shell_lines(path.read_text(encoding="utf-8"))
    return [line.split() for line in lines if re.search(r"\bhelm (install|upgrade)\b", line)]


@pytest.mark.parametrize("doc", DOCS, ids=by_name)
def test_every_document_names_the_same_versions(doc: Path) -> None:
    assert versions(doc) == VERSIONS


@pytest.mark.parametrize("doc", DOCS, ids=by_name)
def test_every_helm_install_pins_the_chart_the_documents_name(doc: Path) -> None:
    found = chart_commands(doc)
    assert {argv[4] for argv in found} == set(CHARTS), found
    for argv in found:
        assert argv[:3] == ["helm", "upgrade", "--install"], argv
        assert option(argv, "--version") == CHARTS[argv[4]], argv


def test_no_other_kit_file_installs_a_chart() -> None:
    """A fourth copy of the command would be one no test here reads."""
    tracked = subprocess.run(["git", "ls-files", "."], cwd=KIT, check=True, capture_output=True, text=True).stdout
    paths = [KIT / line for line in tracked.splitlines() if line.endswith((".md", ".sh", ".yaml", ".yml"))]
    assert {path for path in paths if chart_commands(path)} == set(DOCS)


def test_the_live_suites_use_those_versions() -> None:
    """They take the charts from the README's commands, and Kubernetes from the node image."""
    kubernetes = re.fullmatch(r"kindest/node:v([\d.]+)@sha256:[0-9a-f]{64}", NODE_IMAGE)
    assert kubernetes and kubernetes.group(1) == VERSIONS.kubernetes
    assert f"--version {VERSIONS.kyverno_chart} " in readme_kyverno_steps()
    pinned = [path.name for path in sorted((KIT.parent / "e2e").glob("*.py")) if names_a_chart(path)]
    assert not pinned, "a live suite names a chart version of its own"


def names_a_chart(path: Path) -> bool:
    return any(version in path.read_text(encoding="utf-8") for version in (VERSIONS.kyverno_chart, VERSIONS.falco_chart))


def test_layer_1_checks_the_policies_with_the_same_kyverno() -> None:
    assert f"release: v{VERSIONS.kyverno}\n" in POLICY_CHECK.read_text(encoding="utf-8")


def test_the_assessment_names_the_same_versions() -> None:
    text = EVALUATE.read_text(encoding="utf-8")
    assert re.findall(r"chart ([\d.]+) \((Kyverno|Falco) ([\d.]+)\)", text) == [
        (VERSIONS.kyverno_chart, "Kyverno", VERSIONS.kyverno),
        (VERSIONS.falco_chart, "Falco", VERSIONS.falco),
    ]


@pytest.mark.parametrize("phase", PHASES)
def test_start_here_gives_the_readmes_commands(phase: str) -> None:
    """The live suite runs START_HERE.md's, so this is what makes its result true of the README."""
    assert commands(phases(START_HERE)[phase]) == commands(phases(README)[phase])
    relative = re.compile(r"[ =](?:kyverno|vap|rbac|networkpolicies|falco)/(?!kyverno )\S*")
    assert relative.findall(phases(START_HERE)[phase]) == [], f"START_HERE.md's reader is not in {LAYER_2_IN_CLONE}"


def test_the_installer_prints_the_readmes_commands() -> None:
    printed = [line.replace("layer-2-kubernetes/", "") for line in commands(INSTALLER.read_text(encoding="utf-8"))]
    readme = {phase: commands(phases(README)[phase]) for phase in PHASES}
    wanted = [*readme["install"], *readme["watch"], *readme["enforce"]]
    assert [line for line in wanted if line not in printed] == []


def test_the_apply_step_takes_in_every_layer_2_manifest_that_is_not_an_example() -> None:
    applied = {line.removeprefix("kubectl apply -f ").split("/")[0] for line in commands(phases(README)["apply"])}
    held = {path.parent.name for path in README.parent.glob("*/*.yaml")}
    assert held - applied == {"falco", "gatekeeper", "pss"}  # Helm's files, the alternative to Kyverno, a sample pod


def test_the_enforce_step_changes_every_policy(tmp_path: Path) -> None:
    [edit, *_] = commands(phases(README)["enforce"])
    policies = tmp_path / "kyverno"
    policies.mkdir()
    for path in (README.parent / "kyverno").iterdir():
        (policies / path.name).write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    subprocess.run(["bash", "-e", "-c", edit], cwd=tmp_path, check=True)
    text = "".join(path.read_text(encoding="utf-8") for path in policies.glob("*.yaml"))
    assert text.count("validationActions: [Deny]") == text.count("kind: ValidatingPolicy") == 6
    assert "validationActions: [Audit]" not in text


def test_no_kit_file_uses_the_old_policy_type() -> None:
    old = re.compile("validationFailureAction|clusterpolic(?:y|ies)", re.I)
    found = subprocess.run(["git", "ls-files", "."], cwd=KIT, check=True, capture_output=True, text=True).stdout
    assert [name for name in found.splitlines() if old.search((KIT / name).read_text(encoding="utf-8"))] == []


ANSWERS = ("The API server answers", "Kyverno's webhook answers", "Falco answers", "Nothing refuses it.", "The command runs in")


@pytest.mark.parametrize("step", verify_steps().values(), ids=lambda step: step.title)
def test_every_verify_step_says_who_answers_in_each_mode(step) -> None:
    for mode in (step.audit, step.enforce):
        assert mode.says.startswith(ANSWERS), mode


def test_a_verify_step_that_audit_mode_lets_through_is_a_dry_run() -> None:
    """Without the flag, a reader who types it on an auditing cluster has done the thing."""
    let_through = [step for step in verify_steps().values() if step.audit.says.startswith("Nothing refuses it.")]
    assert len(let_through) == 4
    for step in let_through:
        assert "--dry-run=server" in step.script, step.title


def test_the_step_the_live_suite_leaves_out_is_in_the_readme() -> None:
    assert TRIP in verify_steps()
