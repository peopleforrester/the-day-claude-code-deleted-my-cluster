# ABOUTME: Holds the live Falco suites to printing what Falco's pods said when a check on them fails.
# ABOUTME: The suites delete their cluster on the way out, so a failure on a GitHub runner has no other record (#75).

from __future__ import annotations

import os
from pathlib import Path

import pytest
from e2e.kit_cluster import Cluster
from e2e.kit_falco_cluster import saying_what_falco_said


def cluster_with_stub_kubectl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Cluster:
    stub = tmp_path / "kubectl"
    stub.write_text('#!/bin/sh\necho "kubectl said: $*"\necho "and on stderr" >&2\nexit 1\n', encoding="utf-8")
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    return Cluster(tmp_path)


def test_a_failed_check_carries_the_pods_and_the_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cluster = cluster_with_stub_kubectl(tmp_path, monkeypatch)
    with pytest.raises(AssertionError) as caught, saying_what_falco_said(cluster):
        raise AssertionError("the rollout timed out")
    said = str(caught.value)
    assert said.startswith("the rollout timed out")
    for command in ("get pods", "describe pods", "logs"):
        assert f"kubectl said: -n falco {command}" in said
    assert "and on stderr" in said


@pytest.mark.parametrize("logs", ["falco", "falcoctl-artifact-install", "falcoctl-artifact-install --previous"])
def test_a_failed_check_carries_the_log_of_each_container_falco_needs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, logs: str
) -> None:
    """The init container downloads Falco's stock rules. When it fails, Falco never starts and has no log.

    Its own log is the current attempt's, which is empty just after a restart, so the one before is needed too.
    """
    cluster = cluster_with_stub_kubectl(tmp_path, monkeypatch)
    with pytest.raises(AssertionError) as caught, saying_what_falco_said(cluster):
        raise AssertionError("the rollout timed out")
    assert f"kubectl said: -n falco logs -l app.kubernetes.io/name=falco -c {logs} --tail=60" in str(caught.value)


def test_a_check_that_passes_runs_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cluster = cluster_with_stub_kubectl(tmp_path, monkeypatch)
    monkeypatch.setattr(cluster, "run", lambda *args: pytest.fail(f"ran {args}"))
    with saying_what_falco_said(cluster):
        pass
