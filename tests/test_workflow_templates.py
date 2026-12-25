# ABOUTME: Holds the kit's workflow templates, the root workflows/ and this repo's own .github/workflows/ to SHA-pinned actions and narrow permissions.
# ABOUTME: Readers copy the first two into their own repos, so a regression there ships to them (#27, #41, #75).

from __future__ import annotations

import os
import re
import subprocess
import textwrap
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = REPO_ROOT / "guardrails-three-layer" / "layer-1-git-ci" / ".github" / "workflows"
KIT_TEMPLATES = sorted(TEMPLATE_DIR.glob("*.yml"))
# Not active here, since they sit outside .github/, so no scan of this repo's
# own workflows covers them; workflows/README.md tells readers to copy them.
ROOT_WORKFLOWS = sorted((REPO_ROOT / "workflows").glob("*.yml"))
OWN_WORKFLOWS = sorted((REPO_ROOT / ".github" / "workflows").glob("*.yml"))
TEMPLATES = KIT_TEMPLATES + ROOT_WORKFLOWS + OWN_WORKFLOWS

USES = re.compile(r"^\s*(?:-\s+)?uses:\s*(\S+)(.*)$")
PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
VERSION_COMMENT = re.compile(r"^\s+#\s+v?\d+(\.\d+)*$")


def _ids(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def _uses(path: Path) -> list[tuple[int, str, str]]:
    found = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        match = USES.match(line)
        if match:
            found.append((number, match.group(1), match.group(2)))
    return found


def _top_level_block(path: Path, key: str) -> list[str]:
    """The indented lines under a top-level key, such as the workflow-level permissions."""
    lines = path.read_text(encoding="utf-8").splitlines()
    block: list[str] = []
    inside = False
    for line in lines:
        if not line.startswith((" ", "\t")) and line.strip():
            inside = line.rstrip() == f"{key}:"
            continue
        if inside and line.strip():
            block.append(line.strip())
    return block


def test_templates_found() -> None:
    """Guard against the glob finding nothing and every check passing vacuously."""
    names = {path.name for path in KIT_TEMPLATES}
    assert {"merge-queue.yml", "policy-check.yml", "pr-validation.yml", "security-scan.yml"} <= names
    assert {path.name for path in ROOT_WORKFLOWS} >= {"ci.yml", "e2e.yml"}
    assert {path.name for path in OWN_WORKFLOWS} >= {"falco-rootful.yml"}


@pytest.mark.parametrize("template", TEMPLATES, ids=_ids)
def test_actions_pinned_by_sha_with_version(template: Path) -> None:
    for number, ref, rest in _uses(template):
        assert PINNED.match(ref), f"{template.name}:{number}: {ref} is not pinned by full commit SHA"
        assert VERSION_COMMENT.match(rest), f"{template.name}:{number}: {ref} has no version comment"


@pytest.mark.parametrize("template", TEMPLATES, ids=_ids)
def test_checkout_drops_credentials(template: Path) -> None:
    lines = template.read_text(encoding="utf-8").splitlines()
    for index, line in enumerate(lines):
        if not re.search(r"uses:\s*actions/checkout@", line):
            continue
        step = []
        for following in lines[index + 1 :]:
            if re.match(r"^\s*-\s", following) or not following.startswith("        "):
                break
            step.append(following.strip())
        assert "persist-credentials: false" in step, (
            f"{template.name}:{index + 1}: actions/checkout keeps its credentials"
        )


@pytest.mark.parametrize("template", TEMPLATES, ids=_ids)
def test_workflow_level_permissions_are_read_only(template: Path) -> None:
    permissions = _top_level_block(template, "permissions")
    assert permissions, f"{template.name} sets no workflow-level permissions"
    writes = [entry for entry in permissions if entry.split(":", 1)[1].split("#")[0].strip() != "read"]
    assert not writes, f"{template.name} grants {writes} to every job; grant them on the job that needs them"


def test_trivy_action_is_the_advisory_safe_release() -> None:
    """GHSA-69fq-xp46-6x23 names 0.35.0 the one trivy-action tag the March 2026 compromise did not rewrite."""
    refs = [ref for template in TEMPLATES for _, ref, _ in _uses(template) if "trivy-action" in ref]
    assert refs == ["aquasecurity/trivy-action@57a97c7e7821a5776cebc9bb87c984fa69cba8f1"]


def _policy_check_step(name: str) -> str:
    """The script of the one policy-check.yml step with this name."""
    text = (TEMPLATE_DIR / "policy-check.yml").read_text(encoding="utf-8")
    steps = re.findall(rf"^      - name: {name}\n        run: \|\n((?:          .*\n|\n)+)", text, re.MULTILINE)
    assert len(steps) == 1, f"policy-check.yml has {len(steps)} steps named {name!r}"
    return textwrap.dedent(steps[0])


def _run_conftest_step(
    tmp_path: Path, stub_body: str, dirs: tuple[str, ...] = ("policy", "k8s", "manifests")
) -> tuple[int, str]:
    """policy-check.yml's conftest step, in a reader's repo holding dirs, with a stubbed CLI."""
    repo = tmp_path / "repo"
    repo.mkdir()
    for name in dirs:
        (repo / name).mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "conftest"
    stub.write_text(f"#!/bin/sh\necho \"called: $*\"\n{stub_body}\n", encoding="utf-8")
    stub.chmod(0o755)
    result = subprocess.run(
        ["bash", "-e", "-c", _policy_check_step("run")],
        cwd=repo,
        env={**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    return result.returncode, result.stdout


@pytest.mark.parametrize(
    ("dirs", "targets"),
    [
        (("policy", "k8s", "manifests"), "k8s/ manifests/"),
        (("policy", "k8s"), "k8s/"),
        (("policy", "manifests"), "manifests/"),
    ],
    ids=["both", "k8s-only", "manifests-only"],
)
def test_conftest_step_checks_the_directories_that_exist(tmp_path: Path, dirs: tuple[str, ...], targets: str) -> None:
    """conftest exits 1 on a path that does not exist, so a repo with one of the two names only that one."""
    code, output = _run_conftest_step(tmp_path, "echo '6 tests, 6 passed'", dirs)
    assert code == 0, output
    assert output.splitlines() == [f"called: test --policy policy/ {targets}", "6 tests, 6 passed"]


@pytest.mark.parametrize(
    ("stub_body", "printed"),
    [
        ("echo 'FAIL - k8s/pod.yaml - main - hostPID: true is forbidden.'; exit 1", "hostPID: true is forbidden."),
        ("echo 'Error: running test: load: rego_parse_error' >&2; exit 1", "rego_parse_error"),
    ],
    ids=["violation", "rego-error"],
)
def test_conftest_step_fails_and_prints_when_conftest_fails(tmp_path: Path, stub_body: str, printed: str) -> None:
    """conftest reports a violation on stdout and an error of its own on stderr."""
    code, output = _run_conftest_step(tmp_path, stub_body)
    assert code != 0, output
    assert printed in output


@pytest.mark.parametrize("dirs", [("policy",), ("k8s", "manifests"), ()], ids=["no-manifests", "no-policy", "neither"])
def test_conftest_step_says_so_when_there_is_nothing_to_check(tmp_path: Path, dirs: tuple[str, ...]) -> None:
    code, output = _run_conftest_step(tmp_path, "exit 1", dirs)
    assert code == 0, output
    assert "Nothing to check" in output and "called:" not in output


def _run_kyverno_apply(tmp_path: Path, stdout: str, exit_code: int, *, with_manifests: bool = True) -> tuple[int, str]:
    """policy-check.yml's kyverno apply step, in a reader's repo with two policies and a stubbed CLI."""
    (tmp_path / "kyverno" / "tests").mkdir(parents=True)
    for name in ("a.yaml", "b.yaml", "tests/kyverno-test.yaml"):
        kind = "Test" if name.startswith("tests/") else "ValidatingPolicy"
        (tmp_path / "kyverno" / name).write_text(f"kind: {kind}\n", encoding="utf-8")
    if with_manifests:
        (tmp_path / "k8s").mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "kyverno"
    stub.write_text(f"#!/bin/sh\necho \"called: $*\"\necho '{stdout}'\nexit {exit_code}\n", encoding="utf-8")
    stub.chmod(0o755)
    result = subprocess.run(
        ["bash", "-e", "-c", _policy_check_step("apply")],
        cwd=tmp_path,
        env={**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode, result.stdout


def test_policy_check_passes_when_every_policy_applied(tmp_path: Path) -> None:
    code, output = _run_kyverno_apply(tmp_path, "Applying 2 policy rule(s) to 1 resource(s)...", 0)
    assert code == 0, output
    assert "called: apply kyverno/a.yaml kyverno/b.yaml --resource k8s/" in output


def test_policy_check_fails_and_prints_when_the_cli_fails(tmp_path: Path) -> None:
    code, output = _run_kyverno_apply(tmp_path, "Error: failed to compile policy", 1)
    assert code != 0
    assert "failed to compile policy" in output


@pytest.mark.parametrize("applied", ["Applying 1 policy rule(s)", "Applying 0 policy rule(s)", "something else"])
def test_policy_check_fails_when_the_cli_skipped_a_policy(tmp_path: Path, applied: str) -> None:
    """Kyverno CLI 1.20.0 exits 0 after skipping a file it cannot parse."""
    code, output = _run_kyverno_apply(tmp_path, applied, 0)
    assert code != 0, output
    assert "::error::" in output


def test_policy_check_says_so_when_there_is_nothing_to_check(tmp_path: Path) -> None:
    code, output = _run_kyverno_apply(tmp_path, "unused", 1, with_manifests=False)
    assert code == 0, output
    assert "Nothing to check" in output and "called:" not in output


def test_policy_check_pins_a_cli_that_reads_policies_kyverno_io() -> None:
    text = (TEMPLATE_DIR / "policy-check.yml").read_text(encoding="utf-8")
    release = re.search(r"release: v(\d+)\.(\d+)\.\d+$", text, re.MULTILINE)
    assert release and (int(release.group(1)), int(release.group(2))) >= (1, 20), "the kit's policies are v1 types"
