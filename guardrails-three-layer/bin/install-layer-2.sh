#!/usr/bin/env bash
# ABOUTME: Apply Layer 2 Kubernetes guardrails (Kyverno policies, VAP, RBAC, NetworkPolicy) to the current kubectl context.
# ABOUTME: Does NOT install Kyverno itself, and stops without it (see layer-2-kubernetes/README.md).
set -euo pipefail

if ! command -v kubectl >/dev/null 2>&1; then
    echo "kubectl not found on PATH." >&2
    exit 1
fi

if ! kubectl cluster-info >/dev/null 2>&1; then
    echo "kubectl cluster-info failed. Point kubectl at a cluster first." >&2
    exit 2
fi

if ! kubectl get crd validatingpolicies.policies.kyverno.io >/dev/null 2>&1; then
    cat >&2 <<'EOF'
This cluster has no Kyverno that serves policies.kyverno.io. Nothing was applied.

Install Kyverno first, then run this script again:

    helm repo add kyverno https://kyverno.github.io/kyverno/
    helm repo update
    helm upgrade --install kyverno kyverno/kyverno -n kyverno --create-namespace --version 3.10.0 \
      --set admissionController.replicas=3 \
      --set admissionController.container.resources.limits.memory=1Gi
    kubectl -n kyverno wait --for=condition=Available deployment --all --timeout=5m
EOF
    exit 3
fi

CTX="$(kubectl config current-context)"
cat <<EOF
About to apply Layer 2 resources to:
    context: ${CTX}
    server:  $(kubectl config view --minify -o jsonpath='{.clusters[0].cluster.server}')

Manifests:
    - Kyverno policies (in audit mode, unless you have edited them)
    - ai-workspace namespace + least-priv RBAC
    - NetworkPolicy: default-deny + IMDS block
    - ValidatingAdmissionPolicy (K8s 1.30+)

Tested on Kubernetes 1.37.0, with Kyverno 1.20.0 (chart 3.10.0) and Falco 0.45.2
(chart 9.2.2).
EOF
read -r -p "Continue? [y/N] " ans
[[ "${ans}" =~ ^[yY]$ ]] || { echo "Aborted."; exit 0; }

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/layer-2-kubernetes"

echo
echo "Applying Kyverno policies"
kubectl apply -f "${SRC}/kyverno/"

echo
echo "Applying ai-workspace namespace + RBAC"
kubectl apply -f "${SRC}/rbac/ai-agent.yaml"

echo
echo "Applying NetworkPolicies"
kubectl apply -f "${SRC}/networkpolicies/ai-workspace.yaml"

echo
echo "Applying ValidatingAdmissionPolicy (K8s 1.30+)"
# Capture the listing before searching it. Piped straight into grep -q under
# pipefail, kubectl dies of SIGPIPE once grep has its match, and a cluster that
# serves the API took the skip branch (#34). `|| true` also keeps the listing
# when kubectl exits 1 because one unrelated API group failed discovery.
api_resources="$(kubectl api-resources || true)"
if grep -q validatingadmissionpolicies <<< "${api_resources}"; then
    kubectl apply -f "${SRC}/vap/deny-privileged.yaml"
else
    echo "  ValidatingAdmissionPolicy not available on this API server. Skipping."
fi

cat <<'EOF'

Layer 2 core applied.

Next steps, with every path relative to guardrails-three-layer/:

  1) Install Falco if you haven't:
       helm repo add falcosecurity https://falcosecurity.github.io/charts
       helm repo update
       helm upgrade --install falco falcosecurity/falco -n falco --create-namespace --version 9.2.2 \
         --values layer-2-kubernetes/falco/values.yaml \
         --set-file 'customRules.falco-rules-ai-agent\.yaml=layer-2-kubernetes/falco/falco-rules-ai-agent.yaml'
       kubectl -n falco rollout status daemonset/falco --timeout=5m

  2) Leave the Kyverno policies in audit mode for one week and watch what they would refuse:
       kubectl get policyreports -A
       kubectl get events -A --field-selector reason=PolicyViolation
       kubectl get --raw /metrics | grep 'policy_check_total{enforcement_action="audit".*policy="vpol-'

  3) After a week with no false positives, enforce:
       sed -i.bak 's/validationActions: \[Audit\]/validationActions: [Deny]/' layer-2-kubernetes/kyverno/*.yaml
       kubectl apply -f layer-2-kubernetes/kyverno/
       kubectl get validatingpolicies.policies.kyverno.io -o custom-columns=NAME:.metadata.name,ACTIONS:.spec.validationActions

  4) See each part answer, in audit mode and again after you enforce: "Verify" in
     layer-2-kubernetes/README.md

EOF
