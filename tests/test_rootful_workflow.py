# ABOUTME: Holds .github/workflows/falco-rootful.yml to its triggers, its runner, its pinned tools and the suite's own command.
# ABOUTME: Runs its install step with curl stubbed, so a download that is not the pinned file fails the job (#75).

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import textwrap
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "falco-rootful.yml"
TOOLS = ("KIND", "KUBECTL", "HELM")


def text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def install_script() -> str:
    steps = re.findall(r"^      - name: Install kind, kubectl and helm\n(?:        .*\n)*?        run: \|\n((?:          .*\n)+)", text(), re.M)
    assert len(steps) == 1, "the install step has moved"
    return textwrap.dedent(steps[0])


def pinned(tool: str) -> tuple[str, str]:
    """The version and the SHA-256 the workflow gives for a tool."""
    version = re.search(rf"^      {tool}_VERSION: (v\d+\.\d+\.\d+)$", text(), re.M)
    digest = re.search(rf"^      {tool}_SHA256: ([0-9a-f]{{64}})$", text(), re.M)
    assert version and digest, f"{tool} is not pinned by version and SHA-256"
    return version.group(1), digest.group(1)


def test_it_runs_the_suite_on_a_github_hosted_runner() -> None:
    assert re.findall(r"^    runs-on: (.+)$", text(), re.M) == ["ubuntu-24.04"]
    assert re.findall(r"^        run: (uv run .+)$", text(), re.M) == ["uv run pytest -q e2e_rootful"]
    assert "continue-on-error" not in text() and "|| true" not in text()


def test_it_runs_weekly_by_hand_and_when_what_it_tests_changes() -> None:
    assert re.findall(r'^    - cron: "(\d+ \d+ \* \* \d)"$', text(), re.M), "no weekly schedule"
    assert re.search(r"^  workflow_dispatch:$", text(), re.M)
    push = re.search(r"^  push:\n((?:    .*\n)+)", text(), re.M)
    assert push and "branches: [staging, main]" in push.group(1)
    assert re.findall(r'^      - "(.+)"$', push.group(1), re.M) == [
        "guardrails-three-layer/layer-2-kubernetes/**",
        "e2e/kit_*.py",
        "e2e_rootful/**",
        ".github/workflows/falco-rootful.yml",
    ]


def run_install(tmp_path: Path, digests: dict[str, str]) -> tuple[subprocess.CompletedProcess[str], Path]:
    """The install step as GitHub runs it, with a curl that writes the URL it was given into the file."""
    stubs, runner = tmp_path / "stubs", tmp_path / "runner"
    stubs.mkdir()
    runner.mkdir()
    curl = stubs / "curl"
    curl.write_text('#!/bin/sh\nfor last; do :; done\nprintf %s "$last" > "$3"\n', encoding="utf-8")
    curl.chmod(0o755)
    env = {**os.environ, "PATH": f"{stubs}{os.pathsep}{os.environ['PATH']}"}
    env |= {"RUNNER_TEMP": str(runner), "GITHUB_PATH": str(tmp_path / "github-path")}
    for tool in TOOLS:
        env |= {f"{tool}_VERSION": pinned(tool)[0], f"{tool}_SHA256": digests[tool]}
    result = subprocess.run(
        ["bash", "-e", "-c", install_script()], env=env, cwd=tmp_path, capture_output=True, text=True, timeout=60
    )
    return result, runner


def urls() -> dict[str, str]:
    kind, kubectl, helm = (pinned(tool)[0] for tool in TOOLS)
    return {
        "KIND": f"https://github.com/kubernetes-sigs/kind/releases/download/{kind}/kind-linux-amd64",
        "KUBECTL": f"https://dl.k8s.io/release/{kubectl}/bin/linux/amd64/kubectl",
        "HELM": f"https://get.helm.sh/helm-{helm}-linux-amd64.tar.gz",
    }


@pytest.mark.parametrize("altered", TOOLS)
def test_a_download_that_is_not_the_pinned_file_fails_the_job(tmp_path: Path, altered: str) -> None:
    digests = {tool: hashlib.sha256(url.encode()).hexdigest() for tool, url in urls().items()}
    result, _ = run_install(tmp_path, {**digests, altered: "0" * 64})
    assert result.returncode != 0
    names = {"KIND": "kind", "KUBECTL": "kubectl", "HELM": "helm.tar.gz"}
    assert f"{names[altered]}: FAILED" in result.stdout, result.stdout + result.stderr
    assert not (tmp_path / "github-path").exists(), "the tools reached PATH"
