# Layer 2: Kubernetes admission + runtime

**Build second. Requires cluster infrastructure. Catches destructive actions
at the cluster boundary even when the commit bypassed review.**

Two halves:

- **Admission time.** Kyverno (or OPA/Gatekeeper) intercepts writes at the
  API server. Blocks `kubectl delete ns kube-system` before etcd is touched.
- **Runtime.** Falco watches syscalls. Catches host-level
  actions the API server never saw (`kubeadm reset` over SSH on a node,
  `etcd --force-new-cluster`, `netplan apply`, `rm -rf /var/lib/etcd`).

You need both. The incident playbook has actions in both domains.

---

## Files in this directory

```
kyverno/
  01-protect-system-namespaces.yaml        block DELETE/UPDATE of kube-system et al.
  02-disallow-sensitive-hostpaths.yaml     block /etc/kubernetes, /var/lib/etcd, /etc/netplan mounts
  03-pss-baseline.yaml                     privileged, host ns, privilege escalation
  04-block-exec-kube-system.yaml           no kubectl exec into protected namespaces
  05-restrict-clusteradmin-binding.yaml    no new cluster-admin bindings
gatekeeper/
  protected-namespaces.yaml                 same namespace-protection policy in Rego
rbac/
  ai-agent.yaml                             least-priv ServiceAccount + Role + RoleBinding + Namespace
networkpolicies/
  ai-workspace.yaml                         default-deny + egress to kube-dns + IMDS block
pss/
  ai-agent-worker.yaml                      example hardened Pod spec for agent workloads
vap/
  deny-privileged.yaml                      ValidatingAdmissionPolicy (built-in, K8s 1.30+)
falco/
  falco-rules-ai-agent.yaml                 custom rules for the incident pattern
  values.yaml                               Helm values with modern_ebpf + falcosidekick; does not carry the rules
```

---

## Install

**One-time install of Kyverno + Falco:**

```bash
helm repo add kyverno https://kyverno.github.io/kyverno/
helm repo add falcosecurity https://falcosecurity.github.io/charts
helm repo update

kubectl create ns kyverno 2>/dev/null || true
helm upgrade --install kyverno kyverno/kyverno -n kyverno \
  --set replicaCount=3 \
  --set admissionController.replicas=3 \
  --set admissionController.container.resources.limits.memory=1Gi

kubectl create ns falco 2>/dev/null || true
helm upgrade --install falco falcosecurity/falco -n falco --version 9.2.2 \
  --values falco/values.yaml \
  --set-file 'customRules.falco-rules-ai-agent\.yaml=falco/falco-rules-ai-agent.yaml'
```

Chart 9.2.2 is Falco 0.45.2. The `--set-file` line loads the kit's own rules.
Without it Falco runs with its stock rules alone and prints no warning. The
[rule table](#which-of-the-kits-falco-rules-are-live) below names the nine rules
this install makes live and the three it does not.

Falco needs a kernel with BTF and real root on the node, which includes the
machine under a kind cluster: its eBPF probe does not load under rootless Docker
or Podman.

**Apply the policies in Audit mode first (one week), then Enforce:**

```bash
# Audit mode: PolicyReports show what would have blocked, nothing rejected
kubectl apply -f kyverno/

# Watch the reports
kubectl get policyreports -A -w

# After a week with no false positives, flip to Enforce
sed -i 's/validationFailureAction: Audit/validationFailureAction: Enforce/g' kyverno/*.yaml
kubectl apply -f kyverno/
```

**Create the ai-workspace namespace with least-privilege RBAC:**

```bash
kubectl apply -f rbac/ai-agent.yaml
kubectl apply -f networkpolicies/ai-workspace.yaml
```

---

## Verify

**The first check that would have stopped the talk's incident:**

```bash
# Should be denied
kubectl delete ns kube-system
# Kyverno: validation error: Deletion of protected namespace 'kube-system' is not allowed.
```

**Privileged pod block:**

```bash
cat <<EOF | kubectl apply -f -
apiVersion: v1
kind: Pod
metadata: { name: badpod, namespace: default }
spec:
  containers:
    - name: c
      image: busybox
      securityContext: { privileged: true }
EOF
# Kyverno denies.
```

**Falco destructive-command trip:**

```bash
# On a node Falco covers. The program is a copy of `true` named kubeadm, so nothing is reset.
mkdir ~/falco-check && cp "$(command -v true)" ~/falco-check/kubeadm
~/falco-check/kubeadm reset falco-check-1
rm -r ~/falco-check

# From wherever you run kubectl:
kubectl -n falco logs -l app.kubernetes.io/name=falco -c falco --tail=-1 | grep falco-check-1
# A JSON line whose output reads:
# EMERGENCY: kubeadm reset executed (user=... cmd=kubeadm reset falco-check-1 parent=bash)
```

---

## Which of the kit's Falco rules are live

`falco/falco-rules-ai-agent.yaml` holds twelve rules. The install above makes
nine of them live. The other three need more than the kit installs.

| Rule | Priority | After the install above |
|---|---|---|
| AI Agent Ran kubeadm reset | EMERGENCY | live |
| AI Agent Destructive etcdctl or etcd Invocation | EMERGENCY | live |
| AI Agent Modified Netplan Configuration | CRITICAL | live |
| Unauthorized Access to etcd Data Directory | CRITICAL | live |
| Static Pod Manifest Modified | CRITICAL | live |
| Shell Spawned In Kubernetes System Pod | CRITICAL | live |
| Container Runtime Socket Accessed From Container | CRITICAL | live |
| ServiceAccount Token Read By Unexpected Process | CRITICAL | live |
| AI Agent Recursive Force Delete | EMERGENCY | live |
| Pod Deleted In Kubernetes System Namespace | CRITICAL | not live: needs the k8saudit plugin |
| Exec Into Kubernetes System Pod | CRITICAL | not live: needs the k8saudit plugin |
| Privileged Pod Created At Runtime | CRITICAL | not live: needs the k8saudit plugin |

The last three read Kubernetes audit events. They need Falco's `k8saudit` plugin
and a kube-apiserver configured to send its audit log to it, and the kit sets up
neither. Falco drops the three when it loads the file, so they never fire.

**What the rest of Layer 2 allows Falco.** `falco/values.yaml` runs Falco with
five capabilities and no privileged container, so `vap/deny-privileged.yaml` and
Kyverno policy 03 need no exemption. Policy 02 lets the `falco` service account
in the `falco` namespace mount `/boot`, `/etc`, `/proc` and `/sys/kernel`,
read-only. It also lets that account mount `/run/containerd`, `/run/crio` and
`/run/k3s/containerd`, writable, because Falco gets container names from the
runtime's socket there: containerd's, CRI-O's or k3s's. A process that can use
that socket as root controls every container on the node. Anyone who can create
pods in that namespace can use all of this, so give no agent access to it.

**What policy 02 will report that you installed on purpose.** It covers
`/etc/cni`, `/var/lib/kubelet`, `/sys`, `/run/containerd`, `/run/crio` and
`/run/k3s/containerd` with everything below them. Storage drivers, GPU device
plugins, network plugins and agents that talk to the container runtime mount
paths there. Kyverno's default settings skip the ones in
`kube-system`. Before you enforce, find the rest in the Audit week's reports.
Give each an exemption by service account and namespace, like the one Falco has
in the file. An agent among them that connects to a runtime's socket also
raises `Container Runtime Socket Accessed From Container`, in `kube-system` too.

---

## Kyverno vs Gatekeeper: pick one

| Dimension                   | Kyverno                 | OPA/Gatekeeper         |
|-----------------------------|-------------------------|------------------------|
| Language                    | YAML (K8s-native)       | Rego DSL               |
| Learning curve              | Low                     | Steep                  |
| Mutation                    | First-class             | Limited                |
| Generation (new resources)  | Yes                     | No                     |
| Image verification          | Cosign first-class      | External tool          |
| Non-K8s use                 | K8s-only                | General-purpose        |
| Managed offerings           | -                       | Azure Policy, GKE PC   |

**Pick Kyverno** for K8s-only, YAML-first, need mutation/generation.
**Pick Gatekeeper** when Rego is already in your stack. They coexist as
separate validating webhooks.

---

## What admission control cannot catch (and why Falco exists)

- **Host commands.** `kubeadm reset`, `etcdctl` on a local socket,
  `rm -rf /var/lib/etcd` from SSH. API server never sees them.
- **Kubelet bypass.** Direct hits on `https://node:10250/pods`.
- **Already-running privileged pods.** `kubectl exec` into an existing one
  skips admission.
- **`failurePolicy: Ignore`** on the webhook. Run three replicas, set
  `failurePolicy: Fail`, narrow the exclusions.

See: [../three-layers.md](../three-layers.md#layer-2-kubernetes-admission-control-and-runtime-detection)

---

## Operational cost budget

- Kyverno: 3 replicas × ~1 GiB RAM
- Falco: DaemonSet (1 pod/node) with modern_ebpf driver, ~256 MiB RAM each
- OPA/Gatekeeper (if using): 3 replicas × ~512 MiB
- Falcosidekick: 1 replica × ~128 MiB
- Tuning time: measure in engineering weeks, not days. Start in Audit, read
  PolicyReports, then flip to Enforce.
