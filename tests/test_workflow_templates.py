# ABOUTME: Holds the kit's workflow templates, the root workflows/ and this repo's own .github/workflows/ to SHA-pinned actions and narrow permissions.
# ABOUTME: Readers copy the first two into their own repos, so a regression there ships to them (#27, #41, #75).

from __future__ import annotations

import json
import os
import re
import subprocess
import textwrap
from pathlib import Path

import pytest
import yaml

from tests.github_expressions import evaluate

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


def test_trivy_action_is_a_release_checked_against_the_advisory() -> None:
    """v0.36.0, checked against GHSA-69fq-xp46-6x23: see decisions.md, #89, before moving it."""
    refs = [ref for template in TEMPLATES for _, ref, _ in _uses(template) if "trivy-action" in ref]
    assert refs == ["aquasecurity/trivy-action@ed142fd0673e97e23eac54620cfb913e5ce36c25"]


SECURITY_SCAN = TEMPLATE_DIR / "security-scan.yml"


def _security_scan_jobs() -> dict[str, str]:
    """Each job of security-scan.yml by name, as text."""
    jobs = SECURITY_SCAN.read_text(encoding="utf-8").split("\njobs:\n")[1]
    parts = re.split(r"^  ([\w-]+):\n", jobs, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def _steps(job: str) -> list[str]:
    """A job's steps as text, each from its dash to the next one."""
    return re.split(r"^      - ", job.split("    steps:\n")[1], flags=re.MULTILINE)[1:]


def _security_scan_script(job: str, name: str) -> str:
    """The script of the one step with this name in a security-scan.yml job."""
    steps = [step for step in _steps(_security_scan_jobs()[job]) if step.startswith(f"name: {name}\n")]
    assert len(steps) == 1, f"{job} has {len(steps)} steps named {name!r}"
    return textwrap.dedent(steps[0].split("        run: |\n")[1])


def _run_security_scan_script(job: str, name: str, repo: Path) -> subprocess.CompletedProcess[str]:
    output = repo / "github_output"
    output.touch()
    return subprocess.run(
        ["bash", "-e", "-c", _security_scan_script(job, name)],
        cwd=repo,
        env={**os.environ, "GITHUB_OUTPUT": str(output)},
        capture_output=True,
        text=True,
        check=False,
    )


def test_codeql_action_is_a_supported_major() -> None:
    """GitHub deprecates CodeQL Action v3 in December 2026 and names v4 its successor (#79)."""
    found = [
        (template.name, version)
        for template in TEMPLATES
        for _, ref, rest in _uses(template)
        if ref.startswith("github/codeql-action/")
        for version in re.findall(r"# v(\d+)", rest)
    ]
    assert found, "no template uses the CodeQL action"
    assert all(int(major) >= 4 for _, major in found), found


def test_results_are_uploaded_only_where_github_takes_them() -> None:
    """A private repo without Code Security refuses the upload, which failed a clean scan (#79)."""
    env = _top_level_block(SECURITY_SCAN, "env")
    assert "CODE_SCANNING: ${{ !github.event.repository.private || vars.CODE_SCANNING == 'true' }}" in env
    uploading = {}
    for name, job in _security_scan_jobs().items():
        uploads = [step for step in _steps(job) if "github/codeql-action/upload-sarif@" in step]
        if uploads:
            uploading[name] = job
        for step in uploads:
            assert re.search(r"^        if: .*env\.CODE_SCANNING == 'true'$", step, re.MULTILINE), f"{name}: {step}"
    assert uploading.keys() == {"checkov", "trivy-fs", "kube-linter"}
    for name, job in uploading.items():
        granted = re.findall(r"^      ([\w-]+: \w+)", job.split("    steps:\n")[0], re.MULTILINE)
        assert {"contents: read", "security-events: write", "actions: read"} == set(granted), name


def test_a_failed_scan_fails_its_required_job() -> None:
    """Skipping the upload must not be what lets a violation through."""
    for name in ("checkov", "trivy-fs"):
        job = _security_scan_jobs()[name]
        assert "continue-on-error" not in job and "soft_fail" not in job, name


def _trivy_inputs() -> set[str]:
    """The lines of the trivy-fs job's scan step, without their comments."""
    steps = [step for step in _steps(_security_scan_jobs()["trivy-fs"]) if "aquasecurity/trivy-action@" in step]
    assert len(steps) == 1, steps
    return {line.split(" #")[0].strip() for line in steps[0].splitlines()}


def test_trivy_fails_only_on_the_severities_it_names() -> None:
    """trivy-action drops `severity` from a SARIF scan unless told to keep it (#81)."""
    inputs = _trivy_inputs()
    assert {"format: sarif", "severity: CRITICAL,HIGH", 'limit-severities-for-sarif: "true"'} <= inputs, inputs


def test_trivy_release_is_named() -> None:
    """The action's own default is older than some rules Trivy downloads, and skips them (#89)."""
    inputs = _trivy_inputs()
    assert "version: v0.77.0" in inputs, inputs


# gitleaks-action v2.3.9's supportedEvents (src/index.js). It exits 1 on any other, and v3.0.0 lists the same four.
GITLEAKS_ACTION_EVENTS = {"push", "pull_request", "workflow_dispatch", "schedule"}


@pytest.mark.parametrize(
    ("event_name", "event", "runs_action"),
    [
        ("push", {"created": True}, False),
        ("push", {"created": False}, True),
        ("pull_request", {"action": "opened"}, True),
        ("merge_group", {"action": "checks_requested"}, False),
    ],
    ids=["first-push", "push", "pull-request", "merge-queue"],
)
def test_gitleaks_runs_the_one_scan_that_can_read_the_event(
    event_name: str, event: dict[str, object], runs_action: bool
) -> None:
    """gitleaks-action cannot scan a push whose first commit has no parent (#91), and refuses merge_group (#92)."""
    workflow = yaml.safe_load(SECURITY_SCAN.read_text(encoding="utf-8"))
    github = {"event_name": event_name, "event": event}
    checkout, *scans = workflow["jobs"]["gitleaks"]["steps"]
    assert checkout["uses"].startswith("actions/checkout@") and "if" not in checkout
    ran = [step for step in scans if evaluate(step["if"], github)]
    assert len(ran) == 1, ran
    assert ran[0].get("uses", "").startswith("gitleaks/gitleaks-action@") is runs_action, ran


def test_gitleaks_action_gets_no_event_it_refuses() -> None:
    """Every event the workflow runs on, so a trigger added later is held to it too (#92)."""
    workflow = yaml.safe_load(SECURITY_SCAN.read_text(encoding="utf-8"))
    triggers = workflow[True]  # YAML 1.1 reads the key `on` as true
    assert {"push", "pull_request", "merge_group"} <= triggers.keys()
    steps = workflow["jobs"]["gitleaks"]["steps"]
    actions = [step for step in steps if step.get("uses", "").startswith("gitleaks/gitleaks-action@")]
    assert len(actions) == 1, actions
    given = {name for name in triggers if evaluate(actions[0]["if"], {"event_name": name, "event": {}})}
    assert given and given <= GITLEAKS_ACTION_EVENTS, given - GITLEAKS_ACTION_EVENTS


def test_gitleaks_scan_refuses_a_download_with_another_hash(tmp_path: Path) -> None:
    """The live run of this script, with the real release, is e2e/test_kit_gitleaks_live.py."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool, body in (("curl", "echo other > gitleaks.tar.gz"), ("tar", 'echo "tar ran"')):
        (bin_dir / tool).write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        (bin_dir / tool).chmod(0o755)
    result = subprocess.run(
        ["bash", "-e", "-c", _security_scan_script("gitleaks", "scan first push or merge queue")],
        env={"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "RUNNER_TEMP": str(tmp_path), "SHA256": "0" * 64},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "gitleaks.tar.gz: FAILED" in result.stdout and "tar ran" not in result.stdout, result.stdout


@pytest.mark.parametrize("exists", [True, False], ids=["k8s", "no-k8s"])
def test_kube_linter_runs_only_when_there_is_a_directory_to_lint(tmp_path: Path, exists: bool) -> None:
    if exists:
        (tmp_path / "k8s").mkdir()
    result = _run_security_scan_script("kube-linter", "find manifests", tmp_path)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "github_output").read_text(encoding="utf-8") == ("found=true\n" if exists else "")
    assert ("Nothing to check" in result.stdout) is not exists
    after = _steps(_security_scan_jobs()["kube-linter"])[2:]
    assert len(after) == 3
    for step in after:
        assert re.search(r"^        if: steps\.manifests\.outputs\.found == 'true'", step, re.MULTILINE), step


@pytest.mark.parametrize(
    ("sarif", "code"),
    [
        ('{"runs": [{"results": [{"ruleId": "privileged-container"}]}]}', 0),
        ('{"runs": [{"results": []}]}', 0),
        ("", 1),
        (None, 1),
    ],
    ids=["findings", "clean", "empty-file", "no-file"],
)
def test_kube_linter_fails_when_the_linter_wrote_no_results(tmp_path: Path, sarif: str | None, code: int) -> None:
    """kube-linter writes an empty file when it cannot load the directory or finds no object in it."""
    if sarif is not None:
        (tmp_path / "kube-linter.sarif").write_text(sarif, encoding="utf-8")
    result = _run_security_scan_script("kube-linter", "check the linter ran", tmp_path)
    assert result.returncode == code, result.stdout + result.stderr
    assert ("::error::" in result.stdout) is (code == 1)


def test_trivy_findings_are_printed_where_there_is_no_upload(tmp_path: Path) -> None:
    finding = {
        "message": {"text": "Severity: HIGH\nMessage: runs privileged"},
        "locations": [{"physicalLocation": {"artifactLocation": {"uri": "k8s/pod.yaml"}}}],
    }
    (tmp_path / "trivy-fs.sarif").write_text(json.dumps({"runs": [{"results": [finding]}]}), encoding="utf-8")
    result = _run_security_scan_script("trivy-fs", "print findings", tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "k8s/pod.yaml\nSeverity: HIGH\nMessage: runs privileged\n\n"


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
