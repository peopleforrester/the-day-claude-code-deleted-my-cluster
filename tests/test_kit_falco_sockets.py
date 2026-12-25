# ABOUTME: Holds the kit's Falco list of runtime sockets to each path under /run and /var/run, and its rule to an open or a connect of each.
# ABOUTME: Offline; e2e/test_kit_falco_rules.py has the Falco release the kit installs validate the same file (#86, #87).

from __future__ import annotations

import re

import pytest
import yaml
from e2e.kit_falco import RULES

SOCKET_LIST = "ai_agent_container_runtime_sockets"
CONNECTED = "ai_agent_connected_to_container_runtime_socket"
SOCKETS = {
    "Docker": "docker.sock",
    "containerd": "containerd/containerd.sock",
    "CRI-O": "crio/crio.sock",
    "k3s": "k3s/containerd/containerd.sock",
}


def entries(kind: str) -> dict[str, dict]:
    """Each `list`, `macro` or `rule` in the kit's Falco file, by name."""
    loaded = yaml.safe_load(RULES.read_text(encoding="utf-8"))
    return {entry[kind]: entry for entry in loaded if kind in entry}


def test_the_socket_list_names_each_runtimes_socket_under_run_and_var_run() -> None:
    """Falco compares the path a process opened as text, so a link from /var/run to /run does not make the two one."""
    wanted = [f"{base}/{socket}" for socket in SOCKETS.values() for base in ("/var/run", "/run")]
    assert sorted(entries("list")[SOCKET_LIST]["items"]) == sorted(wanted)


def matches(fd_name: str) -> bool:
    """Whether the runtime socket rule's own test of fd.name, macro and list included, matches this value."""
    condition = " ".join(entries("rule")["Container Runtime Socket Accessed From Container"]["condition"].split())
    events, _, on_name = condition.partition(" and container and ")
    assert events == "(evt.type in (open,openat,openat2,connect))"
    connected = " ".join(entries("macro")[CONNECTED]["condition"].split())
    assert on_name == f"(fd.name in ({SOCKET_LIST}) or {CONNECTED})"
    terms = connected.removeprefix("(").removesuffix(")").split(" or ")
    endings = [re.fullmatch(r'fd\.name endswith "([^"]+)"', term) for term in terms]
    assert all(endings), connected
    return fd_name in entries("list")[SOCKET_LIST]["items"] or fd_name.endswith(tuple(end[1] for end in endings if end))


def test_the_socket_rule_matches_every_listed_path_opened_or_connected_to() -> None:
    """Falco names a connected Unix socket by two kernel addresses, then the path its server bound (#87)."""
    paths = entries("list")[SOCKET_LIST]["items"]
    assert [path for path in paths if not matches(path)] == []
    assert [path for path in paths if not matches(f"ffff8f2a01c3b400->ffff8f2a01c3a800 {path}")] == []


@pytest.mark.parametrize("path", ["/srv/run/docker.sock", "/run/other.sock", "/run/docker.sock.bak"])
def test_the_socket_rule_leaves_other_sockets_alone(path: str) -> None:
    assert not matches(path)
    assert not matches(f"ffff8f2a01c3b400->ffff8f2a01c3a800 {path}")
