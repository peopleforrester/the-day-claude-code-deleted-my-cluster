# ABOUTME: Holds the container runtime sockets the kit's Falco rules file lists to each runtime's path under /run and /var/run.
# ABOUTME: Offline; e2e/test_kit_falco_rules.py has the Falco release the kit installs validate the same file (#86).

from __future__ import annotations

import yaml
from e2e.kit_falco import RULES

SOCKET_LIST = "ai_agent_container_runtime_sockets"
SOCKETS = {
    "Docker": "docker.sock",
    "containerd": "containerd/containerd.sock",
    "CRI-O": "crio/crio.sock",
    "k3s": "k3s/containerd/containerd.sock",
}


def entries(kind: str) -> dict[str, dict]:
    """Each `list` or `rule` in the kit's Falco file, by name."""
    loaded = yaml.safe_load(RULES.read_text(encoding="utf-8"))
    return {entry[kind]: entry for entry in loaded if kind in entry}


def test_the_socket_list_names_each_runtimes_socket_under_run_and_var_run() -> None:
    """Falco compares the path a process opened as text, so a link from /var/run to /run does not make the two one."""
    wanted = [f"{base}/{socket}" for socket in SOCKETS.values() for base in ("/var/run", "/run")]
    assert sorted(entries("list")[SOCKET_LIST]["items"]) == sorted(wanted)


def test_the_socket_rule_matches_against_that_list() -> None:
    rule = entries("rule")["Container Runtime Socket Accessed From Container"]
    assert f"fd.name in ({SOCKET_LIST})" in rule["condition"]
