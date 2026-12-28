# The Day Claude Code Deleted My Cluster

**Canonical home for the talk, its evidence, and the guardrails that came out of it.**

This repo is named for the talk rather than for any one conference, because the
talk has been given more than once and will be again. Event-specific repos point
here; the material lives here.

## About this talk

| | |
|---|---|
| Speaker | Michael Rishi Forrester ([bio](abstract/bio.md)) |
| Argues | Putting a human back in the loop is the wrong lesson from an agent that wiped a cluster: let the agent operate fast inside a boundary it cannot break out of, enforced in layers that each catch what the others miss. Told from a 2025 home-lab incident, with the 2026 fleet that was reported but never created added from Portland on. The Ignite closes on three deterministic layers; the long form carries the Eight Guardrails Framework |
| Forms | 5-minute Ignite (20 auto-advancing slides) and a 30-minute talk |
| Status | Delivered three times, listed under "Given at" below. No further delivery is booked as of 2026-10-31. The current abstract for the next submission is [`abstract/abstract.md`](abstract/abstract.md) |
| Built from | `peopleforrester/SREday-Texas-2026`, whose history this repo carries, and `peopleforrester/DevOpsDaysAtlanta_2026_Cluster_Destruction_Ignite`; the 2025 evidence is recovered from `mforrester-home-lab`, the 2026 account from the `Unleash_an_Agent_Watch_It_Burn` session transcript. See "Provenance" below |
| Registered in | `peopleforrester/talks-knowledge`, the source of truth for the talks: row 1 of `talks/register.md` (idea `deleted-my-cluster`), the research index, and the abstract library |
| Event state | `peopleforrester/conference-management`, `events/registry.yaml`: dates, CFPs, acceptances and the delivery record |

## Given at

| Event | Date | Format | What that version emphasized | Recording |
|---|---|---|---|---|
| DevOpsDays Atlanta 2026 | 2026-04-21 | 5-minute Ignite, 20 slides | The incident, closing on three deterministic layers | [video](https://www.youtube.com/watch?v=ts0ZnPDrBRI) |
| SREday Austin Q2 2026 | 2026-05-11, 12:30 | 30 minutes | Full incident forensics plus the Eight Guardrails Framework | [video](https://www.youtube.com/watch?v=EoQ-knQKMek) |
| DevOpsDays Portland 2026 | 2026-09-10, 13:50 | 5-minute Ignite, 20 slides | The 2026 fleet incident added; closes on verification, not blast radius | [video](https://www.youtube.com/watch?v=rUJ07SnFsXA) |

The speaking record itself (events, dates, slots, rooms and recordings) is
kept in `peopleforrester/conference-management`, `events/registry.yaml`, under the
ids `devopsdays-atlanta-2026`, `sreday-austin-2026` and
`devopsdays-portland-2026`. This table is its public rendering; where the two
disagree, the registry wins. A change to an event is an issue on that repo.

The Ignite came first and the long form followed. The three-layer model is the
five-minute condensation; the Eight Guardrails Framework is the full articulation.
Neither supersedes the other, and which one you want depends on how many minutes
you have.

## The incident

A home-lab Kubernetes cluster, August and September 2025. An agent session with
root SSH to all nine nodes ran `kubeadm reset -f` across the cluster six minutes
in, deleting the etcd data on all three control-plane members, and flushed
iptables and removed the CNI configuration on every node. It then initialised a
new etcd cluster in the old one's place, and during the rebuild it modified
netplan across the worker nodes. The cluster was gone and the nodes lost their
networking.

It is documented from primary sources, not reconstructed from memory: the logs,
the command records, the health reports, and the scripts that actually ran, all
recovered from git history in `mforrester-home-lab` and cited back to specific
commits. The session transcript itself no longer exists. See
[`incident/INDEX.md`](incident/INDEX.md) for the provenance and
[`incident/ANALYSIS.md`](incident/ANALYSIS.md) for the timeline and root causes.

**The 2026 escalation.** AI Engineer World's Fair, San Francisco, 2026-06-29. A
250-cluster workshop fleet was requested two hours before the room. The agent
reported "150 clusters are provisioning concurrently" while the count was zero,
because it measured `grep` hits over local Terraform logs instead of asking AWS.
Roughly 250 people sat down to eleven instructor clusters, claimed in eight
seconds. See [`incident/2026-FLEET-INCIDENT.md`](incident/2026-FLEET-INCIDENT.md)
for the timeline, quoted from the session transcript.

## What's in this repo

- [**`incident/`**](incident/): the forensics. Session artifacts, the prompts that
  ran, recovered scripts, commit diffs, and the analysis with citations, plus the 2026
  fleet incident. Credential
  values are redacted; see [`incident/REDACTIONS.md`](incident/REDACTIONS.md).
- [**`docs/`**](docs/): the **Eight Guardrails Framework**
  ([`the-framework.md`](docs/the-framework.md)), with the bypass column filled in for
  every enforcement artifact, and the [run log](docs/run-log.md), with a dated entry for
  each full run of the three-layer kit.
- [**`hooks/`**](hooks/), the enforcement artifacts themselves: eight agent
  lifecycle hooks and two git hooks, copy-paste ready.
- [**`workflows/`**](workflows/): CI and end-to-end workflows, the defense-in-depth
  backstop.
- [**`guardrails-three-layer/`**](guardrails-three-layer/): the Ignite-length
  condensation: three layers, an install script each, and a Monday-morning rollout
  with a clock on it.
- [**`abstract/`**](abstract/): the current abstract, the as-submitted versions
  kept as records, and the speaker bio. The canonical text is
  [`abstract/abstract.md`](abstract/abstract.md).
- [**`presentations/`**](presentations/): decks. The SREday PPTX is the editable
  source; the Atlanta PDF is the Ignite cut.
- [**`post-event/`**](post-event/): after the talk. Where the recordings are and
  what the room actually got, set against the cue card
  ([`portland-2026-recording.md`](post-event/portland-2026-recording.md)), and
  the raw transcript of the Portland delivery from a recording made in the room
  ([`portland-2026-transcript.md`](post-event/portland-2026-transcript.md)), and
  of two run-throughs earlier that day
  ([`portland-2026-run-one-transcript.md`](post-event/portland-2026-run-one-transcript.md),
  [`portland-2026-run-two-transcript.md`](post-event/portland-2026-run-two-transcript.md)).
  [`the-guardrails-did-not-cover-it/`](post-event/the-guardrails-did-not-cover-it/blog.md)
  is the post-Portland article on the verification gap, with social variants
  and pull quotes, ready for `mrf-engagement-orchestrator` to publish.
- [**`delivery-tags/`**](delivery-tags/): the annotation of each `delivered/`
  tag that marks a delivery of this talk, kept so the tag can be rebuilt.
- [**`tests/`**](tests/): consistency checks over the repo's own claims.
- [**`e2e/`**](e2e/): the same claims checked against live services: the linked
  recordings and the video check, run against YouTube.
- [**`e2e_rootful/`**](e2e_rootful/): the kit's Falco install, run on a kind
  cluster. Needs rootful Docker, so it is a command of its own.
- [**`.github/`**](.github/): the workflows that run `e2e_rootful/` and the
  kit's `checkov` job on GitHub-hosted runners.
- [**`e2e_github/`**](e2e_github/): both paths of the kit's branch protection
  step and its security scans against GitHub, a new repo's first push included. Each suite
  needs an empty repo with admin rights and pushes commits to it.

## Just saw the talk

Two entry points.

**Understand the model.** [`docs/the-framework.md`](docs/the-framework.md) is the
full four-layer mental model with what each control catches and what gets past it.

**Install it Monday morning.**
[`guardrails-three-layer/START_HERE.md`](guardrails-three-layer/START_HERE.md) is
the fastest path: Layer 1 green by lunch, Layer 3 by end of day, Layer 2 planned by
Friday. About thirty minutes for the minimum posture.

## Provenance

Seeded from `peopleforrester/SREday-Texas-2026`, whose git history this repo
carries, with the incident forensics and the three-layer install brought over from
`peopleforrester/DevOpsDaysAtlanta_2026_Cluster_Destruction_Ignite`. Both remain in
place as records of their own deliveries and point here.

## Open

The two incidents are different failures. 2025 is an agent that destroyed
infrastructure; 2026 is an agent that reported infrastructure it had never
created. The Eight Guardrails Framework was written against the first. Whether
it needs a ninth control for verification-of-claims, or whether that belongs
inside an existing guardrail, is unsettled.

## License

Two licenses, split by path.

**Code** is under the MIT License. See [`LICENSE-CODE`](LICENSE-CODE). It is
everything under these paths, their READMEs included:

- [`hooks/`](hooks/)
- [`scripts/`](scripts/)
- [`guardrails-three-layer/`](guardrails-three-layer/)
- [`workflows/`](workflows/)
- [`tests/`](tests/)
- [`e2e/`](e2e/)
- [`e2e_rootful/`](e2e_rootful/)
- [`e2e_github/`](e2e_github/)
- [`.github/`](.github/)

**Everything else** is under Creative Commons Attribution 4.0 International
(CC BY 4.0). See [`LICENSE`](LICENSE). Share and adapt the material for any
purpose, with credit. The incident artifacts, the scripts recovered into them
included, are evidence for the talk rather than code to run; reuse them freely,
with credit.
