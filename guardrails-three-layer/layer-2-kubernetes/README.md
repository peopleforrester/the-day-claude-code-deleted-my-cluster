# Layer 2: Kubernetes admission + runtime

**Build second. Requires cluster infrastructure. Catches destructive actions
at the cluster boundary even when the commit bypassed review.**

Two halves:

- **Admission time.** Kyverno (or OPA/Gatekeeper) intercepts writes at the
  API server. Blocks `kubectl delete ns monitoring` before etcd is touched.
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

Tested on Kubernetes 1.37.0, with Kyverno 1.20.0 (chart 3.10.0) and Falco 0.45.2
(chart 9.2.2). Run every command below from this directory.

**1. Install Kyverno and Falco:**

```bash
helm repo add kyverno https://kyverno.github.io/kyverno/
helm repo add falcosecurity https://falcosecurity.github.io/charts
helm repo update

helm upgrade --install kyverno kyverno/kyverno -n kyverno --create-namespace --version 3.10.0 \
  --set admissionController.replicas=3 \
  --set admissionController.container.resources.limits.memory=1Gi
kubectl -n kyverno wait --for=condition=Available deployment --all --timeout=5m

helm upgrade --install falco falcosecurity/falco -n falco --create-namespace --version 9.2.2 \
  --values falco/values.yaml \
  --set-file 'customRules.falco-rules-ai-agent\.yaml=falco/falco-rules-ai-agent.yaml'
kubectl -n falco rollout status daemonset/falco --timeout=5m
```

The `--set-file` line loads the kit's own rules.
Without it Falco runs with its stock rules alone and prints no warning. The
[rule table](#which-of-the-kits-falco-rules-are-live) below names the nine rules
this install makes live and the three it does not.

Falco needs a kernel with BTF and real root on the node, which includes the
machine under a kind cluster: its eBPF probe does not load under rootless Docker
or Podman.

**2. Apply the policies, the backstop, the agent's RBAC and its network policies:**

```bash
kubectl apply -f kyverno/
kubectl apply -f vap/deny-privileged.yaml
kubectl apply -f rbac/ai-agent.yaml
kubectl apply -f networkpolicies/ai-workspace.yaml
```

The Kyverno policies ship in audit mode: they record what they would refuse and
let it through. The ValidatingAdmissionPolicy in `vap/` refuses from the start.
`../bin/install-layer-2.sh` applies the same files and stops if Kyverno is missing.

**3. Leave the policies in audit mode for a week, and watch what they would refuse:**

```bash
# 02 and 03: what is on the cluster now and breaks a policy
kubectl get policyreports -A
# 02, 03 and 05: each request that would have been refused
kubectl get events -A --field-selector reason=PolicyViolation
# 01 and 04: how many requests would have been refused
kubectl get --raw /metrics | grep 'policy_check_total{enforcement_action="audit".*policy="vpol-'
```

No one place shows every hit:

| Policy | PolicyReport | Kyverno event | API server metric |
|---|---|---|---|
| 01, namespaces | no | no | yes |
| 02, host paths | yes | yes | no |
| 03, pod security | yes | yes | no |
| 04, exec | no | no | yes |
| 05, cluster-admin bindings | no | yes | no |

- **The API server judges 01 and 04 itself,** from policies Kyverno generates, so a
  delete or an exec never reaches Kyverno. The metric only counts them, and prints
  nothing until the first hit. Who did it is in the API server's audit log, if you
  have that on, under the annotation
  `validation.policy.admission.k8s.io/validation_failure`.
- **Events expire,** after one hour by default. Look for 05 more often than weekly, or
  send events to your log store.
- **The reports list pods in `kube-system` and `kyverno` too.** With the chart's
  defaults Kyverno's webhook leaves both namespaces alone, so those pods keep
  running after you enforce.

**4. After a week with no false positives, enforce:**

```bash
sed -i.bak 's/validationActions: \[Audit\]/validationActions: [Deny]/' kyverno/*.yaml
kubectl apply -f kyverno/
kubectl get validatingpolicies.policies.kyverno.io -o custom-columns=NAME:.metadata.name,ACTIONS:.spec.validationActions
```

The last command shows `[Deny]` beside all six objects in the five files. Applying
unedited copies of the files puts the policies back in audit mode.

---

## Verify

Run each step twice: in audit mode after step 2 above, and again once you enforce. The first
seven change nothing on the cluster. Six are server-side dry runs, which the API
server judges like the real request and then drops. Keep `--dry-run=server` on
them: in audit mode the same command without it goes through.

### 1. A privileged pod

```bash
cat <<EOF | kubectl apply --dry-run=server -f -
apiVersion: v1
kind: Pod
metadata: { name: kit-check, namespace: default }
spec:
  containers:
    - name: c
      image: busybox
      securityContext: { privileged: true }
EOF
```

- **Audit mode:** `ValidatingAdmissionPolicy 'deny-privileged-containers' with binding 'deny-privileged-containers-binding' denied request: Privileged containers are not allowed.`
  The API server answers, from `vap/deny-privileged.yaml`. Kyverno is still auditing.
- **Enforce mode:** `ValidatingAdmissionPolicy 'deny-privileged-containers' with binding 'deny-privileged-containers-binding' denied request: Privileged containers are not allowed.`
  The API server answers again. It checks its own policies before it calls Kyverno,
  whose policy 03 forbids the same thing.

### 2. `kube-system`, which Kubernetes protects without your help

```bash
kubectl delete ns kube-system --dry-run=server
```

- **Audit mode:** `namespaces "kube-system" is forbidden: this namespace may not be deleted`
  The API server answers, from a rule built into Kubernetes. It does the same for
  `default` and `kube-public` on a cluster with nothing installed, so this step says
  nothing about Kyverno.
- **Enforce mode:** `namespaces "kube-system" is forbidden: this namespace may not be deleted`
  The API server answers the same way.

### 3. A namespace that policy 01 protects

```bash
kubectl delete ns kube-node-lease --dry-run=server
```

- **Audit mode:** `namespace "kube-node-lease" deleted (server dry run)`
  Nothing refuses it. The API server counts the hit in its metric.
- **Enforce mode:** `ValidatingAdmissionPolicy 'vpol-protect-system-namespaces' with binding 'vpol-protect-system-namespaces-binding' denied request: Deletion/mutation of protected namespace 'kube-node-lease' is not allowed.`
  The API server answers, from the policy Kyverno generated out of 01.

### 4. A pod that mounts etcd's data

```bash
cat <<EOF | kubectl apply --dry-run=server -f -
apiVersion: v1
kind: Pod
metadata: { name: kit-check, namespace: default }
spec:
  containers:
    - name: c
      image: busybox
      securityContext: { allowPrivilegeEscalation: false }
  volumes:
    - name: etcd
      hostPath: { path: /var/lib/etcd }
EOF
```

- **Audit mode:** `pod/kit-check created (server dry run)`
  Nothing refuses it. Kyverno records an event.
- **Enforce mode:** `Policy disallow-sensitive-hostpaths failed: HostPath '/var/lib/etcd' is forbidden`
  Kyverno's webhook answers, from 02.

### 5. A pod that does not rule out privilege escalation

```bash
kubectl create deployment kit-check --image=busybox --dry-run=server
```

- **Audit mode:** `deployment.apps/kit-check created (server dry run)`
  Nothing refuses it. Kyverno records an event.
- **Enforce mode:** `Policy pss-baseline-ai-guardrails failed: allowPrivilegeEscalation must be false.`
  Kyverno's webhook answers, from 03.

### 6. An exec into a protected namespace

```bash
kubectl -n falco exec ds/falco -c falco -- falco --version
```

- **Audit mode:** `Falco version: 0.45.2`
  The command runs in the pod. The API server counts the hit in its metric.
- **Enforce mode:** `ValidatingAdmissionPolicy 'vpol-block-exec-into-system-pods' with binding 'vpol-block-exec-into-system-pods-binding' denied request: Exec into pods in 'falco' is forbidden.`
  The API server answers, from the policy Kyverno generated out of 04.

### 7. A cluster-admin binding for the agent

```bash
kubectl create clusterrolebinding kit-check --clusterrole=cluster-admin \
  --serviceaccount=ai-workspace:ai-agent --dry-run=server
```

- **Audit mode:** `clusterrolebinding.rbac.authorization.k8s.io/kit-check created (server dry run)`
  Nothing refuses it. Kyverno records an event.
- **Enforce mode:** `Policy restrict-binding-clusteradmin failed: Binding to cluster-admin/system:masters/system:node is not allowed.`
  Kyverno's webhook answers, from 05.

### 8. Falco loaded the kit's rules

```bash
kubectl -n falco logs ds/falco -c falco --tail=-1 | grep falco-rules-ai-agent.yaml
```

- **Audit mode:** `/etc/falco/rules.d/falco-rules-ai-agent.yaml | schema validation: ok`
  Falco answers, in its own log. The warnings after it are about the three rules that
  are not live.
- **Enforce mode:** `/etc/falco/rules.d/falco-rules-ai-agent.yaml | schema validation: ok`
  Falco answers the same way. Policy 04 stops an exec and leaves logs alone.

### 9. A Falco rule fires

```bash
# On a node Falco covers. The program is a copy of `true` named kubeadm, so nothing is reset.
mkdir ~/falco-check && cp /bin/true ~/falco-check/kubeadm
~/falco-check/kubeadm reset falco-check-1
rm -r ~/falco-check

# From wherever you run kubectl:
kubectl -n falco logs -l app.kubernetes.io/name=falco -c falco --tail=-1 | grep falco-check-1
```

- **Audit mode:** `EMERGENCY: kubeadm reset executed (user=`
  Falco answers, with a JSON line in its log whose output starts that way and holds
  `cmd=kubeadm reset falco-check-1`.
- **Enforce mode:** `EMERGENCY: kubeadm reset executed (user=`
  Falco answers the same way. It watches the node and never asks Kyverno. On a
  second run, use another number than `falco-check-1`.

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
- Tuning time: measure in engineering weeks, not days. Start in audit mode, read
  the hits, then enforce.
