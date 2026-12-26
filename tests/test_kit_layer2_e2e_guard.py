# ABOUTME: Holds the kit's live cluster suites to failing without their tools, using their own kubeconfig, and deleting their cluster.
# ABOUTME: Runs each in a child pytest with docker, kind, kubectl and helm stubbed, so no cluster is made (#66, #67).

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
FALCO_TEST = "e2e_rootful/test_kit_falco_live.py::test_the_running_falco_loaded_the_kits_rules"
LIVE_TESTS = [
    "e2e/test_kit_layer2_live.py::test_every_object_is_a_policies_kyverno_io_type_that_audits",
    "e2e/test_kit_falco_live.py::test_the_running_falco_loaded_the_kits_rules",
    FALCO_TEST,
]
TOOLS = ("docker", "kind", "kubectl", "helm")


def run_live_test(
    live_test: str, tmp_path: Path, tools: dict[str, int], says: str = ""
) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
    """One live test with only these stubs on PATH, each printing `says` and exiting as told, and every call they got."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    bash = shutil.which("bash")
    assert bash, "bash is what the suites run the kit's documented commands with"
    (bin_dir / "bash").symlink_to(bash)
    calls = tmp_path / "calls"
    calls.touch()
    for tool, exit_code in tools.items():
        stub = bin_dir / tool
        stub.write_text(
            f'#!/bin/sh\necho "{tool}|$KUBECONFIG|$HELM_CONFIG_HOME|$HELM_CACHE_HOME|$*" >> "{calls}"\necho "{says}"\n'
            f'echo "{tool} stub says no" >&2\nexit {exit_code}\n',
            encoding="utf-8",
        )
        stub.chmod(0o755)
    env = {**os.environ, "PATH": str(bin_dir), "KUBECONFIG": str(tmp_path / "the-users-own")}
    env |= {"HELM_CONFIG_HOME": str(tmp_path / "the-users-helm"), "HELM_CACHE_HOME": str(tmp_path / "the-users-helm")}
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", live_test],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return result, [line.split("|") for line in calls.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("live_test", LIVE_TESTS)
@pytest.mark.parametrize("missing", TOOLS)
def test_a_missing_tool_fails_and_is_named(tmp_path: Path, live_test: str, missing: str) -> None:
    result, calls = run_live_test(live_test, tmp_path, {tool: 0 for tool in TOOLS if tool != missing})
    assert result.returncode == 1, result.stdout + result.stderr
    assert f"not on PATH: {missing}." in result.stdout
    assert "skipped" not in result.stdout
    assert not calls, "it started work without every tool"


@pytest.mark.parametrize("live_test", LIVE_TESTS)
def test_docker_not_answering_fails_with_its_message(tmp_path: Path, live_test: str) -> None:
    result, calls = run_live_test(live_test, tmp_path, {**dict.fromkeys(TOOLS, 0), "docker": 1})
    assert result.returncode == 1, result.stdout + result.stderr
    assert "docker is not available" in result.stdout and "docker stub says no" in result.stdout
    assert "skipped" not in result.stdout
    assert [tool for tool, *_ in calls] == ["docker"]


def test_the_falco_suite_fails_on_rootless_docker_before_making_a_cluster(tmp_path: Path) -> None:
    """Falco's probe cannot load there, and its pod would only be seen crash-looping."""
    result, calls = run_live_test(FALCO_TEST, tmp_path, dict.fromkeys(TOOLS, 0), says="[name=seccomp,name=rootless]")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "docker is rootless here" in result.stdout
    assert "skipped" not in result.stdout
    assert {tool for tool, *_ in calls} == {"docker"}


@pytest.mark.parametrize("live_test", LIVE_TESTS)
@pytest.mark.parametrize("failing", ["kind", "helm"])
def test_a_failed_setup_deletes_the_cluster_and_touches_no_other_kubeconfig(
    tmp_path: Path, live_test: str, failing: str
) -> None:
    result, calls = run_live_test(live_test, tmp_path, {**dict.fromkeys(TOOLS, 0), failing: 1})
    assert result.returncode == 1, result.stdout + result.stderr

    kind_calls = [args.split() for tool, *_, args in calls if tool == "kind"]
    assert [args[0] for args in kind_calls] == ["create", "delete"], kind_calls
    created, deleted = kind_calls
    name = created[created.index("--name") + 1]
    assert deleted[deleted.index("--name") + 1] == name and name.startswith("kit-layer2-")

    kubeconfig = created[created.index("--kubeconfig") + 1]
    assert deleted[deleted.index("--kubeconfig") + 1] == kubeconfig
    assert Path(kubeconfig).is_relative_to(REPO_ROOT / "tmp")
    assert not Path(kubeconfig).parent.exists(), "the run's directory is still there"
    # `docker info` runs before the cluster exists and reads no kubeconfig.
    assert {config for tool, config, *_ in calls if tool != "docker"} == {kubeconfig}


@pytest.mark.parametrize("live_test", LIVE_TESTS)
def test_the_kyverno_install_reads_no_helm_setup_of_the_users(tmp_path: Path, live_test: str) -> None:
    """Helm reads every repository its user has listed, even with `--repo`, and stops at one with no cached index."""
    _, calls = run_live_test(live_test, tmp_path, {**dict.fromkeys(TOOLS, 0), "helm": 1})
    [(kubeconfig, *homes)] = [call[1:4] for call in calls if call[0] == "helm"]
    # Beside the run's own kubeconfig: pytest's directory, with the user's stand-in, is under tmp/ too.
    assert all(Path(home).is_relative_to(Path(kubeconfig).parent) for home in homes), homes
