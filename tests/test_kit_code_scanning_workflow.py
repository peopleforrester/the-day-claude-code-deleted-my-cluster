# ABOUTME: Holds .github/workflows/kit-code-scanning.yml to the kit's own checkov job, scanning the kit's Layer 1 alone.
# ABOUTME: That workflow is where the kit's upload to code scanning runs in a public repo, so a copy that drifts proves nothing (#79).

from __future__ import annotations

from pathlib import Path

import yaml

from tests.kit_branch_protection import SECURITY_SCAN

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "kit-code-scanning.yml"
LAYER_1 = "guardrails-three-layer/layer-1-git-ci"


def load(path: Path) -> dict:
    # BaseLoader keeps every value as written, so `on` is a key and not true.
    return yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)


def test_its_checkov_job_is_the_kits_with_the_checkout_narrowed_to_layer_1() -> None:
    kit, own = load(SECURITY_SCAN), load(WORKFLOW)
    assert list(own["jobs"]) == ["checkov"]
    job = own["jobs"]["checkov"]
    assert job["steps"][0]["with"].pop("sparse-checkout") == LAYER_1
    assert job == kit["jobs"]["checkov"]
    assert own["env"] == kit["env"]
    assert own["permissions"] == kit["permissions"]


def test_it_runs_by_hand_and_when_layer_1_changes() -> None:
    assert load(WORKFLOW)["on"] == {
        "push": {
            "branches": ["staging", "main"],
            "paths": [f"{LAYER_1}/**", ".github/workflows/kit-code-scanning.yml"],
        },
        "workflow_dispatch": "",
    }
