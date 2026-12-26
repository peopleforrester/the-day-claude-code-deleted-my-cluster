# ABOUTME: Runs security-scan.yml's trivy-fs scan through the pinned trivy-action's own scripts and the Trivy release the job names.
# ABOUTME: Needs the network and curl; fails, never skips, without them (#81, #89).

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SECURITY_SCAN = REPO_ROOT / "guardrails-three-layer" / "layer-1-git-ci" / ".github" / "workflows" / "security-scan.yml"
ACTION = "aquasecurity/trivy-action@"
# The March 2026 compromise put a bad binary in a Trivy release, so this one is held to its hash.
TRIVY = ("v0.77.0", "c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6")
# Trivy's own default, so its databases and rules are downloaded once a day and not once a run.
CACHE = Path.home() / ".cache" / "trivy"
MINIMUM = re.compile(r"minimum_trivy_version: \"?([\d.]+)")
INPUT = re.compile(r"\$\{\{ inputs\.([\w-]+) \}\}")

HARDENED = """\
apiVersion: v1
kind: Pod
metadata:
  name: app
  namespace: app
spec:
  automountServiceAccountToken: false
  securityContext:
    seccompProfile: {type: RuntimeDefault}
  containers:
    - name: app
      image: registry.k8s.io/pause:3.10
      securityContext:
        allowPrivilegeEscalation: false
        privileged: false
        readOnlyRootFilesystem: true
        capabilities: {drop: [ALL]}
"""
PRIVILEGED = HARDENED.replace("privileged: false", "privileged: true")


def download(url: str, target: Path) -> None:
    assert shutil.which("curl"), "curl is not on PATH; this suite downloads the action and Trivy with it"
    result = subprocess.run(
        ["curl", "-sSfL", "-o", str(target), url], capture_output=True, text=True, timeout=300
    )
    assert result.returncode == 0, f"{url} did not download; this suite needs the network: {result.stderr}"


def trivy_step() -> dict:
    """The one step of the kit's trivy-fs job that runs the action."""
    job = yaml.safe_load(SECURITY_SCAN.read_text(encoding="utf-8"))["jobs"]["trivy-fs"]
    steps = [step for step in job["steps"] if step.get("uses", "").startswith(ACTION)]
    assert len(steps) == 1, steps
    return steps[0]


@pytest.fixture(scope="module")
def action(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The action at the kit's pin, with the Trivy the job has it install beside its entrypoint."""
    home = tmp_path_factory.mktemp("trivy-action")
    sha = trivy_step()["uses"].removeprefix(ACTION)
    for name in ("action.yaml", "entrypoint.sh"):
        download(f"https://raw.githubusercontent.com/aquasecurity/trivy-action/{sha}/{name}", home / name)
    (home / "entrypoint.sh").chmod(0o755)

    version, digest = TRIVY
    default = yaml.safe_load((home / "action.yaml").read_text(encoding="utf-8"))["inputs"]["version"]["default"]
    installs = trivy_step()["with"].get("version", default)
    assert installs == version, f"the job installs Trivy {installs}; give TRIVY that version and its hash"
    archive = home / "trivy.tar.gz"
    download(
        f"https://github.com/aquasecurity/trivy/releases/download/{version}/"
        f"trivy_{version.removeprefix('v')}_Linux-64bit.tar.gz",
        archive,
    )
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == digest, "the Trivy download is another file"
    with tarfile.open(archive) as tar:
        tar.extract("trivy", home, filter="data")
    return home


def scan(action: Path, repo: Path) -> tuple[int, str, set[str]]:
    """The scan step as GitHub runs it in `repo`: its exit code, its log and the severities in its report."""
    definition = yaml.safe_load((action / "action.yaml").read_text(encoding="utf-8"))
    given = {
        name: str(value).lower() if isinstance(value, bool) else str(value)
        for name, value in trivy_step()["with"].items()
    }
    assert given.keys() <= definition["inputs"].keys(), "GitHub drops an input the action does not declare"
    inputs = {name: str(spec.get("default", "")) for name, spec in definition["inputs"].items()} | given
    inputs["cache-dir"] = str(CACHE)

    steps = {step["name"]: step for step in definition["runs"]["steps"]}
    clean = {name: value for name, value in os.environ.items() if not name.startswith(("TRIVY_", "INPUT_"))}
    log = ""
    for name in ("Clear Trivy Envs file", "Set Trivy environment variables", "Run Trivy"):
        env = {
            key: INPUT.sub(lambda match: inputs[match.group(1)], str(value))
            for key, value in steps[name].get("env", {}).items()
        }
        result = subprocess.run(
            ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", steps[name]["run"]],
            cwd=repo,
            env={**clean, **env, "PATH": f"{action}{os.pathsep}{os.environ['PATH']}"},
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=600,
        )
        log += result.stdout
        if result.returncode != 0:
            break
    # A scan that broke also exits 1, but leaves no report.
    report = repo / given["output"]
    assert report.is_file() and report.stat().st_size, f"Trivy wrote no report:\n{log}"
    runs = json.loads(report.read_text(encoding="utf-8"))["runs"]
    found = "\n".join(item["message"]["text"] for run in runs for item in run["results"])
    return result.returncode, log, set(re.findall(r"^Severity: (\w+)$", found, re.M))


def severities(action: Path, repo: Path) -> set[str]:
    """Every severity Trivy finds in `repo` with no filter, asked of Trivy itself."""
    result = subprocess.run(
        [str(action / "trivy"), "config", "--quiet", "--format", "json", "k8s"],
        cwd=repo, capture_output=True, text=True, timeout=300,
    )
    assert result.returncode == 0, result.stderr
    results = json.loads(result.stdout).get("Results", [])
    return {finding["Severity"] for entry in results for finding in entry.get("Misconfigurations", [])}


def reader_repo(tmp_path: Path, manifest: str) -> Path:
    (tmp_path / "k8s").mkdir()
    (tmp_path / "k8s" / "pod.yaml").write_text(manifest, encoding="utf-8")
    return tmp_path


def test_medium_and_low_findings_pass(action: Path, tmp_path: Path) -> None:
    repo = reader_repo(tmp_path, HARDENED)
    assert severities(action, repo) == {"MEDIUM", "LOW"}
    code, log, reported = scan(action, repo)
    assert code == 0, log
    assert reported == set(), log


def test_a_high_finding_fails(action: Path, tmp_path: Path) -> None:
    repo = reader_repo(tmp_path, PRIVILEGED)
    assert severities(action, repo) == {"HIGH", "MEDIUM", "LOW"}
    code, log, reported = scan(action, repo)
    assert code != 0, log
    assert reported == {"HIGH"}, log


def release(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.removeprefix("v").split("."))


def test_no_rule_is_skipped_for_needing_a_newer_trivy(action: Path, tmp_path: Path) -> None:
    """Trivy skips such a rule with a warning and the job still passes (#89)."""
    _, log, _ = scan(action, reader_repo(tmp_path, HARDENED))
    assert "minimum trivy version" not in log, f"move the kit's trivy-fs job to a newer Trivy:\n{log}"
    # The rules themselves, so a reworded warning cannot pass unread.
    rules = CACHE / "policy" / "content"
    needs = {
        str(rule.relative_to(rules)): minimum.group(1)
        for rule in rules.rglob("*.rego")
        if (minimum := MINIMUM.search(rule.read_text(encoding="utf-8")))
    }
    assert needs, f"no rule under {rules} names the Trivy it needs:\n{log}"
    newer = {rule: minimum for rule, minimum in needs.items() if release(minimum) > release(TRIVY[0])}
    assert not newer, f"move the kit's trivy-fs job to a newer Trivy: {newer}"
