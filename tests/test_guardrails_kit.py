# ABOUTME: Behavioral tests for the guardrails kit's bin/ scripts, run against a stubbed kubectl and gh.
# ABOUTME: Covers checks that misread on SIGPIPE (#34), branch protection by either path (#82), and Kyverno present or absent (#68).

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.kit_branch_protection import ruleset_rules

REPO_ROOT = Path(__file__).resolve().parent.parent
KIT_BIN = REPO_ROOT / "guardrails-three-layer" / "bin"
EVALUATE = KIT_BIN / "evaluate.sh"
INSTALL_LAYER_2 = KIT_BIN / "install-layer-2.sh"
BASH = shutil.which("bash")
assert BASH is not None, "bash is required on PATH to run the kit tests"

# Enough lines after the match that the producer is still writing, well past
# the pipe buffer, when grep -q has its answer and exits.
FILLER_LINES = 200_000


def filler(prefix: str) -> str:
    return "".join(f"{prefix}-{i:06d}\n" for i in range(FILLER_LINES))


def stub_kubectl(tmp_path: Path, cases: str, outputs: dict[str, str]) -> Path:
    """A kubectl on PATH whose replies are the `case "$*"` arms given, with large outputs in files.

    Each key of `outputs` is written to <bindir>/<key>.txt, and an arm can
    `cat "$OUT/<key>.txt"` to print it. Calls no arm handles exit 1. gh and
    pre-commit are stubbed too, so the real ones never reach a network or the
    host's install.
    """
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for name, text in outputs.items():
        (bindir / f"{name}.txt").write_text(text)
    kubectl = bindir / "kubectl"
    kubectl.write_text(
        "#!/usr/bin/env bash\n"
        f'OUT="{bindir}"\n'
        f'echo "$*" >> "$OUT/calls.log"\n'
        'case "$*" in\n'
        f"{cases}\n"
        "    *) exit 1 ;;\n"
        "esac\n"
    )
    kubectl.chmod(0o755)
    for name in ("gh", "pre-commit"):
        stub = bindir / name
        stub.write_text("#!/usr/bin/env bash\nexit 1\n")
        stub.chmod(0o755)
    return bindir


def run(
    script: Path,
    bindir: Path,
    *,
    cwd: Path,
    home: Path,
    stdin: str = "",
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        **(env or {}),
        "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(home),
    }
    return subprocess.run(
        [BASH, str(script)],
        input=stdin,
        capture_output=True,
        text=True,
        cwd=cwd,
        env=env,
        timeout=60,
    )


# ─── install-layer-2.sh ────────────────────────────────────────────────

VAP_LINE = (
    "validatingadmissionpolicies   admissionregistration.k8s.io/v1   false   "
    "ValidatingAdmissionPolicy\n"
)
API_HEADER = "NAME   SHORTNAMES   APIVERSION   NAMESPACED   KIND\n"

INSTALL_CASES = """
    "cluster-info") exit 0 ;;
    "config current-context") echo test-ctx ;;
    "config view --minify -o jsonpath="*) echo https://127.0.0.1:6443 ;;
    "get crd validatingpolicies.policies.kyverno.io") exit "${CRD_EXIT:-0}" ;;
    "api-resources") cat "$OUT/api-resources.txt" || exit; exit "${API_EXIT:-0}" ;;
    "apply -f "*) echo "applied $3" ;;
"""


def install_layer_2(tmp_path: Path, listing: str, api_exit: int = 0, crd_exit: int = 0):
    bindir = stub_kubectl(tmp_path, INSTALL_CASES, {"api-resources": listing})
    return run(
        INSTALL_LAYER_2,
        bindir,
        cwd=tmp_path,
        home=tmp_path,
        stdin="y\n",
        env={"API_EXIT": str(api_exit), "CRD_EXIT": str(crd_exit)},
    )


def test_install_layer_2_applies_vap_when_the_listing_is_long(tmp_path: Path) -> None:
    # The match comes first and the listing runs on far past it, so grep -q
    # exits while kubectl is still writing. The API is there; it must be used.
    result = install_layer_2(tmp_path, API_HEADER + VAP_LINE + filler("widgets   example.io/v1"))
    assert result.returncode == 0, result.stderr
    assert "deny-privileged.yaml" in result.stdout
    assert "not available on this API server" not in result.stdout


def test_install_layer_2_applies_vap_despite_partial_discovery(tmp_path: Path) -> None:
    # kubectl api-resources exits 1 when one API group fails discovery (a
    # down metrics-server is the usual one) but still lists every other group.
    result = install_layer_2(tmp_path, API_HEADER + VAP_LINE, api_exit=1)
    assert result.returncode == 0, result.stderr
    assert "deny-privileged.yaml" in result.stdout


def test_install_layer_2_skips_vap_when_the_api_is_absent(tmp_path: Path) -> None:
    result = install_layer_2(tmp_path, API_HEADER + filler("widgets   example.io/v1"))
    assert result.returncode == 0, result.stderr
    assert "deny-privileged.yaml" not in result.stdout
    assert "not available on this API server. Skipping." in result.stdout


def test_install_layer_2_applies_every_manifest_when_kyverno_is_there(tmp_path: Path) -> None:
    result = install_layer_2(tmp_path, API_HEADER + VAP_LINE)
    assert result.returncode == 0, result.stderr
    applied = [line.split("/layer-2-kubernetes/")[1] for line in result.stdout.splitlines() if line.startswith("applied ")]
    assert applied == ["kyverno/", "rbac/ai-agent.yaml", "networkpolicies/ai-workspace.yaml", "vap/deny-privileged.yaml"]
    assert "Layer 2 core applied." in result.stdout


def test_install_layer_2_fails_and_applies_nothing_without_kyverno(tmp_path: Path) -> None:
    result = install_layer_2(tmp_path, API_HEADER + VAP_LINE, crd_exit=1)
    assert result.returncode == 3, result.stdout
    assert "Install Kyverno first" in result.stderr
    assert "Layer 2 core applied" not in result.stdout
    calls = (tmp_path / "bin" / "calls.log").read_text().splitlines()
    assert calls == ["cluster-info", "get crd validatingpolicies.policies.kyverno.io"]


# ─── evaluate.sh ───────────────────────────────────────────────────────

EVALUATE_CASES = """
    "config current-context") echo test-ctx ;;
    "cluster-info") exit 0 ;;
    "get ds -A") cat "$OUT/daemonsets.txt" ;;
    "get ns ai-workspace -o jsonpath="*) printf restricted ;;
    "get ns") cat "$OUT/namespaces.txt" ;;
    "auth can-i --list") cat "$OUT/can-i.txt" ;;
    "get clusterroles cluster-admin -o yaml") cat "$OUT/cluster-admin.txt" ;;
"""


@pytest.fixture(scope="module")
def evaluation(tmp_path_factory: pytest.TempPathFactory) -> str:
    """evaluate.sh's report on a cluster whose listings each match first, then run long.

    kyverno and falco namespaces are absent, so the Falco check falls through
    to the daemonset listing. The repo has only a .yml workflow, no .yaml.
    """
    tmp_path = tmp_path_factory.mktemp("evaluate")
    repo = tmp_path / "repo"
    (repo / ".github" / "workflows").mkdir(parents=True)
    (repo / ".github" / "workflows" / "security-scan.yml").write_text("on: push\n")
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    bindir = stub_kubectl(
        tmp_path,
        EVALUATE_CASES,
        {
            "daemonsets": "NAMESPACE   NAME   DESIRED\nsecurity   falco   3\n"
            + filler("apps   node-agent"),
            "namespaces": "NAME   STATUS   AGE\nai-workspace   Active   1d\n"
            + filler("tenant   Active   1d"),
            "can-i": "Resources   Non-Resource URLs   Resource Names   Verbs\n"
            + filler("widgets.example.io   []   []   [get]"),
            "cluster-admin": "apiVersion: rbac.authorization.k8s.io/v1\nkind: ClusterRole\n"
            "metadata:\n  name: cluster-admin\nrules:\n" + filler("- verbs: ['get']  #"),
        },
    )
    home = tmp_path / "home"
    home.mkdir()
    result = run(EVALUATE, bindir, cwd=repo, home=home)
    assert result.returncode == 0, result.stderr
    return result.stdout


def verdict(report: str, label: str) -> str:
    lines = [line for line in report.splitlines() if line.strip().startswith(label)]
    assert len(lines) == 1, f"expected one {label!r} line in:\n{report}"
    return lines[0].rsplit("[", 1)[1].split("]", 1)[0].strip()


@pytest.mark.parametrize(
    "label",
    [
        "Falco installed",
        "ai-workspace ns with PSS restricted",
        "GitHub Actions workflow for security/policy",
    ],
)
def test_evaluate_passes_checks_with_long_listings(evaluation: str, label: str) -> None:
    assert verdict(evaluation, label) == "PASS"


def test_evaluate_reaches_the_cluster_admin_audit(evaluation: str) -> None:
    # Reached only when both the can-i listing and the cluster-admin role
    # read as present.
    assert verdict(evaluation, "cluster-admin bindings audited") == "?"


KYVERNO_POLICIES = "Kyverno policies applied"

# Answers for the CRDs on the cluster: the old type's exists on Kyverno 1.20 too, with nothing in it.
KYVERNO_CASES = """
    "config current-context") echo test-ctx ;;
    "cluster-info") exit 0 ;;
    "get clusterpolicies"*) exit 0 ;;
    "get validatingpolicies.policies.kyverno.io -o jsonpath="*) cat "$OUT/policies.txt" ;;
"""


@pytest.mark.parametrize(
    ("policies", "expected", "detail"),
    [
        ('["Audit"]\n' * 6, "PASS", "6 policy(ies), 0 enforcing"),
        ('["Deny"]\n' * 6, "PASS", "6 policy(ies), 6 enforcing"),
        ('["Deny"]\n["Audit"]\n', "PASS", "2 policy(ies), 1 enforcing"),
        ("", "MISS", "kubectl apply -f layer-2-kubernetes/kyverno/"),
        (None, "MISS", "Kyverno's policies.kyverno.io CRDs not present"),
    ],
    ids=["audit", "enforced", "mixed", "none-applied", "no-kyverno"],
)
def test_evaluate_reads_the_kits_kyverno_policies(
    tmp_path: Path, policies: str | None, expected: str, detail: str
) -> None:
    bindir = stub_kubectl(tmp_path, KYVERNO_CASES, {} if policies is None else {"policies": policies})
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    result = run(EVALUATE, bindir, cwd=repo, home=tmp_path)
    assert result.returncode == 0, result.stderr
    assert verdict(result.stdout, KYVERNO_POLICIES) == expected
    assert f"] {detail}\n" in result.stdout


BRANCH_PROTECTION = "branch protection active on main"

# Answers as GitHub does: a refused call prints its JSON error on stdout and exits 1.
# The real jq reads the filter that follows -q, as gh's own does.
GH_STUB = """#!/usr/bin/env bash
answer() {
    if [[ ! -f "$1" ]]; then
        echo '{"message":"Branch not protected","status":"404"}'
        exit 1
    fi
    if [[ "$filter" ]]; then jq -r "$filter" "$1"; else cat "$1"; fi
}
filter=""
args=("$@")
for i in "${!args[@]}"; do
    [[ "${args[$i]}" == -q ]] && filter="${args[$((i + 1))]}"
done
case "$*" in
    "auth status") exit 0 ;;
    "repo view --json nameWithOwner"*) echo owner/name ;;
    "api "*"repos/owner/name/branches/main/protection"*) answer "$OUT/classic.json" ;;
    "api "*"repos/owner/name/rules/branches/main"*) answer "$OUT/rules.json" ;;
    *) exit 1 ;;
esac
"""


def branch_protection(tmp_path: Path, classic: dict[str, object] | None, rules: list[str] | None) -> str:
    """evaluate.sh's branch protection line when GitHub holds this for main.

    `classic` is None where the branch has no classic protection, and `rules` is
    None where GitHub refuses the rules call.
    """
    bindir = stub_kubectl(tmp_path, "", {})
    (bindir / "gh").write_text(GH_STUB)
    if classic is not None:
        (bindir / "classic.json").write_text(json.dumps(classic))
    if rules is not None:
        (bindir / "rules.json").write_text(json.dumps([{"type": rule} for rule in rules]))
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    result = run(EVALUATE, bindir, cwd=repo, home=tmp_path, env={"OUT": str(bindir)})
    assert result.returncode == 0, result.stderr
    return verdict(result.stdout, BRANCH_PROTECTION)


def test_evaluate_passes_a_main_protected_only_by_the_kits_ruleset(tmp_path: Path) -> None:
    assert branch_protection(tmp_path, classic=None, rules=sorted(ruleset_rules())) == "PASS"


def test_evaluate_passes_a_main_protected_by_path_a(tmp_path: Path) -> None:
    assert branch_protection(tmp_path, classic={"enforce_admins": {"enabled": True}}, rules=[]) == "PASS"


@pytest.mark.parametrize(
    "rules",
    [[], None, ["copilot_code_review"], ["deletion", "non_fast_forward"]],
    ids=["no-rules", "rules-refused", "review-bot-only", "direct-push-allowed"],
)
def test_evaluate_misses_a_main_that_takes_a_direct_push(tmp_path: Path, rules: list[str] | None) -> None:
    assert branch_protection(tmp_path, classic=None, rules=rules) == "MISS"


@pytest.mark.parametrize("rule", ["pull_request", "required_status_checks"])
def test_evaluate_passes_either_rule_that_refuses_a_direct_push(tmp_path: Path, rule: str) -> None:
    assert branch_protection(tmp_path, classic=None, rules=[rule]) == "PASS"
