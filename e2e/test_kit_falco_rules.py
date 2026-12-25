# ABOUTME: Has the Falco release the kit installs validate the kit's rules file and name the rules it loads from it.
# ABOUTME: Needs docker, helm and the network; fails, never skips, without them. Falco itself starts no driver here (#67).

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess

import pytest
from e2e.kit_falco import RULES, chart_version, helm_env, readme_rules

CHART_REPO = "https://falcosecurity.github.io/charts"
IN_POD = "/etc/falco/rules.d/falco-rules-ai-agent.yaml"  # where the chart's customRules puts it


@pytest.fixture(scope="module")
def falco_image(tmp_path_factory: pytest.TempPathFactory) -> str:
    """The Falco image of the chart version the README installs."""
    missing = [tool for tool in ("docker", "helm") if not shutil.which(tool)]
    if missing:
        pytest.fail(f"not on PATH: {', '.join(missing)}. This test runs Falco's image and reads its chart.")
    command = ["helm", "show", "chart", "falco", "--repo", CHART_REPO, "--version", chart_version()]
    env = helm_env(dict(os.environ), tmp_path_factory.mktemp("helm"))
    chart = subprocess.run(command, env=env, capture_output=True, text=True, timeout=60)
    assert chart.returncode == 0, chart.stderr
    version = re.search(r"^appVersion: \"?([\d.]+)\"?$", chart.stdout, re.M)
    assert version, chart.stdout
    return f"docker.io/falcosecurity/falco:{version.group(1)}"


def falco(image: str, *args: str) -> subprocess.CompletedProcess[str]:
    """Falco on the stock configuration, with the kit's rules handed in as a copy."""
    script = f'mkdir -p {IN_POD.rsplit("/", 1)[0]} && cat > {IN_POD} && exec falco "$@"'
    return subprocess.run(
        ["docker", "run", "--rm", "-i", "--entrypoint", "sh", image, "-c", script, "falco", *args],
        input=RULES.read_text(encoding="utf-8"),
        capture_output=True,
        text=True,
        timeout=300,
    )


def test_falco_validates_the_rules_file(falco_image: str) -> None:
    result = falco(falco_image, "-V", IN_POD)
    said = result.stdout + result.stderr
    assert result.returncode == 0, said
    assert f"{IN_POD}: Ok" in said, said
    codes = re.findall(r"^(LOAD_\w+)", said, re.M)
    # The three audit rules, and the five macros nothing else uses, which only the k8saudit plugin gives a source.
    assert sorted(codes) == ["LOAD_UNKNOWN_SOURCE"] * 3 + ["LOAD_UNUSED_MACRO"] * 5, said


def test_falco_loads_the_rules_the_readme_calls_live(falco_image: str) -> None:
    result = falco(falco_image, "-o", "json_output=true", "-L")
    assert result.returncode == 0, result.stderr
    loaded = {rule["info"]["name"]: rule["info"]["priority"].upper() for rule in json.loads(result.stdout)["rules"]}
    documented = readme_rules()
    assert {name for name in documented if name in loaded} == {
        name for name, (_, state) in documented.items() if state == "live"
    }
    for name in documented.keys() & loaded.keys():
        assert loaded[name] == documented[name][0], name
