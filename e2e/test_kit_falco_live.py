# ABOUTME: Installs Falco as the kit's README says on a kind cluster, with its kernel probe off, beside the enforced policies.
# ABOUTME: Checks the rules it loaded and that its pods come back; fails, never skips, without a cluster (#67).

from __future__ import annotations

from collections.abc import Iterator

import pytest
from e2e.kit_cluster import Cluster, kit_cluster
from e2e.kit_falco_cluster import (
    assert_falco_comes_back,
    assert_kit_rules_loaded,
    assert_privileged_pod_refused,
    enforce,
    install_beside_policies,
    loaded_rules,
)

# This suite's hosts run rootless podman, where Falco's eBPF probe cannot load and Falco exits.
# Falco then sees no system calls, so nothing here says a rule fires: e2e_rootful/ keeps the probe.
PROBE_OFF = " --set 'extra.args={-o,engine.kind=nodriver}'"


@pytest.fixture(scope="module")
def cluster() -> Iterator[Cluster]:
    with kit_cluster() as made:
        yield made


@pytest.fixture(scope="module")
def loaded(cluster: Cluster) -> set[str]:
    install_beside_policies(cluster, PROBE_OFF)
    return loaded_rules(cluster)


@pytest.fixture(scope="module")
def beside_enforced(cluster: Cluster, loaded: set[str]) -> Cluster:
    enforce(cluster)
    return cluster


def test_the_running_falco_loaded_the_kits_rules(cluster: Cluster, loaded: set[str]) -> None:
    assert_kit_rules_loaded(cluster, loaded)


def test_falco_comes_back_beside_the_enforced_policies(beside_enforced: Cluster) -> None:
    assert_falco_comes_back(beside_enforced)


def test_a_privileged_pod_in_default_is_still_refused(beside_enforced: Cluster) -> None:
    assert_privileged_pod_refused(beside_enforced)
