# NERV model profiles and serving stack

Companion to `NERV-BASELINE.md`. That document answers "what is broken and why". This one answers "what do we actually run on it, and what does it cost to run".

Scope: the ACM@UIC `nerv` Slurm cluster, three RTX 4000 SFF Ada cards, 20 GB each. Generated 2026-12-07. Nothing here has been deployed. This is a design artifact, not authorization to touch the shared server.

Evidence tags are the same as the baseline: `[V]` verified live or from a primary config, `[R]` read from `acm-uic/IaC`, `[E]` arithmetic estimate with the formula shown, `[?]` unknown with a test that settles it.

---

## 1. The frontier-agnostic model profile schema

The failure mode this schema prevents: a serving plan that quietly depends on one vendor's newest model, so when that model is retired or repriced the plan has to be rewritten by hand. A profile is a description of a **role**, plus the concrete candidate that fills it today, plus what happens when that candidate is gone. Nothing in the schema names a vendor.

### 1.1 Fields

| Field | Type | Required | Meaning |
|---|---|---|---|
| `profile_id` | string | yes | Stable slug for the role, e.g. `role.daily-driver`. Never contains a model name. |
| `role` | enum | yes | `chat`, `code`, `embedding`, `vision`, `audio`, `rerank`, `router`. |
| `candidate_id` | string | yes | Exact repository or artifact identifier for the model filling the role now. |
| `family` | string | yes | Architecture family, for grouping and for KV math reuse. |
| `params_total_b` | number | yes | Total parameters, billions. |
| `params_active_b` | number | yes | Active parameters per token, billions. Equals total for dense models. |
| `quant` | enum | yes | `bf16`, `fp8`, `int8`, `awq4`, `gptq4`, `gguf_q4_k_m`. |
| `weights_bytes` | integer | yes | On-disk weight footprint in bytes, measured or derived. |
| `kv_bytes_per_token` | integer | yes | Bytes of KV cache per token at the declared KV dtype. |
| `max_context_tokens` | integer | yes | Runtime cap after the memory plan, not the model card maximum. |
| `resident_bytes_estimate` | integer | yes | Weights plus runtime overhead plus KV at `max_context_tokens`. |
| `tokens_per_sec` | object | yes | `{value, kind: measured|estimated, basis, measured_at, hardware}`. |
| `license` | string | yes | SPDX identifier as the publisher states it. |
| `access` | enum | yes | `open`, `gated_manual`, `gated_auto`, `private`. |
| `deploy_backend` | enum | yes | `vllm`, `sglang`, `faster-whisper`, `tei`, `custom`. |
| `placement` | object | yes | `{node_role, gpus, replicas, preemptible}`. |
| `frontier_dependents` | array | yes | Capabilities that would regress if no frontier model were reachable. Empty array means fully local-capable. |
| `local_viable` | boolean | yes | Whether this profile can be served on the declared hardware at all. |
| `fallback_chain` | array | yes | Ordered candidate IDs to try when the primary is unavailable. |
| `acceptance` | object | yes | `{check, expect, timeout_s}` run before the profile counts as served. |
| `evidence` | object | yes | `{source, captured_at, method}` for the numbers above. |

Rules enforced by `validate_profile.py` (JSON Schema alone cannot compare two values in an instance, so these live in the validator):

- `params_active_b <= params_total_b`.
- `local_viable` is `false` whenever `resident_bytes_estimate` exceeds the GPU budget; the profile is still recorded so the gap is explicit.
- `frontier_dependents` is recorded per profile so that a vendor retirement is a data edit rather than a rewrite. The validator does not require it to be empty on a local profile, because a local role may still name an optional hosted fallback.
- `tokens_per_sec.kind` is mandatory, so an estimate can never be mistaken for a measurement, and `kind: measured` requires a date.

The validator is stdlib-only on purpose: the cluster image ships Python 3.9 with no `pip`, and `jsonschema` is not importable from the system interpreter on this Mac either. `python3 validate_profile.py model-profile.example.json` runs anywhere.

### 1.2 Example

`model-profile.example.json` in this directory, validated against `model-profile.schema.json`:

```json
{
  "profile_id": "role.daily-driver",
  "role": "chat",
  "candidate_id": "Qwen/Qwen3-14B-AWQ",
  "family": "qwen3-dense",
  "params_total_b": 14.8,
  "params_active_b": 14.8,
  "quant": "awq4",
  "weights_bytes": 8900000000,
  "kv_bytes_per_token": 163840,
  "max_context_tokens": 32768,
  "resident_bytes_estimate": 14300000000,
  "tokens_per_sec": {
    "value": 0,
    "kind": "estimated",
    "basis": "memory-bandwidth ceiling: 280 GB/s / 8.9 GB of weights, no measurement on NERV",
    "measured_at": null,
    "hardware": "RTX 4000 SFF Ada 20GB"
  },
  "license": "Apache-2.0",
  "access": "open",
  "deploy_backend": "vllm",
  "placement": {"node_role": "always-on-replica", "gpus": 1, "replicas": 1, "preemptible": false},
  "frontier_dependents": [],
  "local_viable": true,
  "fallback_chain": ["Qwen/Qwen3-8B-AWQ", "Qwen/Qwen3-4B"],
  "acceptance": {
    "check": "POST /v1/chat/completions with max_tokens=16 returns 200 and non-empty content",
    "expect": "200 and non-empty",
    "timeout_s": 120
  },
  "evidence": {
    "source": "huggingface config.json plus baseline audit section 2",
    "captured_at": "2026-12-07",
    "method": "config fetch and arithmetic"
  }
}
```

---

## 2. What actually fits on a 20 GB Ada card

This is where most plans for this cluster go wrong. `[V]` Each node has one RTX 4000 SFF Ada with 20,475 MiB, no NVLink, and no second card in the same host. Multi-node tensor parallelism is *possible*: vLLM does it through Ray and SGLang does it natively, so the constraint here is economic, not technical. A two-node group would consume two of the three GPUs in the cluster and carry a per-layer all-reduce between hosts. `[?]` The GPU-to-GPU fabric has not been measured; the only link figure on record is 1 GbE for NFS, which says nothing about the compute interconnect and must not be used as a stand-in. Even on a fast fabric the arithmetic is unattractive at this size: sharding a 14B across two 20 GiB cards buys context that a single 8B replica already provides, while halving the number of independent replicas from three to one and a half. The recommendation below is single-GPU for that reason, not because the software cannot shard.

Budget per card: `[E]` 20.0 GiB x 0.90 utilization = 18.0 GiB, minus about 1.5 GiB for activations and CUDA graphs, leaves 16.5 GiB for weights plus KV. Everything in the table is in GiB; decimal GB artifacts are converted, which matters at this margin (17.1 GB is 15.9 GiB, not 17.1 GiB).

KV per token comes from the model config, `[V]` fetched 2026-12-07: `2 x layers x kv_heads x head_dim x bytes`.

| Candidate | Quant | Weights (GiB) | Free for KV (GiB) | KV ceiling (tokens) | Verdict |
|---|---|---:|---:|---:|---|
| Qwen3-8B | awq4 | 4.3 | 12.2 | ~88,900 (config max 40,960) | comfortable |
| Qwen3-8B | fp8 | 7.6 | 8.9 | ~64,500 | comfortable |
| Qwen3-14B | awq4 | 7.7 | 8.8 | ~57,400 (config max 40,960) | comfortable |
| Qwen3-14B | fp8 | 13.8 | 2.7 | ~17,800 | tight |
| Qwen3-VL-8B | awq4 | 4.3 | 12.2 | ~88,900 | comfortable, vision tower not counted |
| Qwen3-VL-8B | fp8 | 7.6 | 8.9 | ~64,500 | comfortable |
| Qwen3-30B-A3B | awq4 | 15.9 | 0.6 | ~6,200 | unvalidated |
| Qwen3-30B-A3B | fp8 | 28.4 | -11.9 | 0 | does not fit |
| Qwen3-32B | awq4 | 17.1 | -0.6 | 0 | does not fit |
| Qwen3-Coder-30B-A3B | awq4 | 15.9 | 0.6 | ~6,200 | unvalidated |
| Qwen3-VL-30B-A3B | awq4 | 16.2 | 0.3 | ~3,200 | unvalidated |
| Qwen3-Embedding-0.6B | bf16 | 1.1 | 15.4 | large | comfortable |

Consequences, stated plainly:

- **8B to 14B dense at 4-bit is the working envelope.** The 14B at 4-bit keeps about 57k of context; the 8B keeps about 89k.
- **The 30B class is marginal, not impossible.** 4-bit weights are 15.9 GiB against a 16.5 GiB allowance, which leaves roughly 6k tokens of KV and nothing for batching. It may start and serve a short prompt; it will not survive a real workload, and CUDA-graph or activation overhead will often push it over at startup. Label it unvalidated until someone runs the acceptance test with a real request mix.
- **32B at 4-bit does not fit.** 17.1 GiB of weights alone exceeds the allowance before any KV exists.
- Three cards, three replicas. Capacity planning is "three of whatever fits", not "one big model".
- `[E]` Single-stream decode ceiling for a 4-bit 14B: 280 GB/s divided by 8.3 GB of weights is about 34 tok/s, before batching. The 8B 4-bit ceiling is about 61 tok/s. These are bandwidth bounds, not measurements.

---

## 3. The refined model list

`[V]` Every `candidate_id` below resolved on the Hugging Face API on 2026-12-07, with the license the publisher declares. All of them are non-gated except where noted. None of these roles lists a frontier model in `frontier_dependents`, which is the property the schema exists to make visible: a hosted model being retired or repriced is a data edit, not a redesign.

| Role | Candidate | License | Access | Why this one | Local viable |
|---|---|---|---|---|---|
| `chat` daily driver | `Qwen/Qwen3-14B-AWQ` | Apache-2.0 | open | Best quality that still leaves ~57k of KV on one card | yes |
| `chat` fallback | `Qwen/Qwen3-8B-AWQ` | Apache-2.0 | open | ~89k of KV, doubles as the low-latency lane | yes |
| `code` | `Qwen/Qwen3-14B-AWQ` | Apache-2.0 | open | Coder-30B-A3B leaves ~6k of KV and is unvalidated; 14B is the strongest comfortable option | yes |
| `vision` | `Qwen/Qwen3-VL-8B-Instruct` at fp8 | Apache-2.0 | open | ~64,500 tokens of KV, vision tower not counted; the 30B-A3B variant leaves ~3,200 and is unvalidated | yes |
| `embedding` | `Qwen/Qwen3-Embedding-0.6B` | Apache-2.0 | open | 1.2 GB, runs on CPU too, keeps a GPU free | yes |
| `audio` transcribe | `openai/whisper-large-v3-turbo` | MIT | open | 1.6 GB, CPU-capable, no GPU contention | yes |
| `rerank` | `Qwen/Qwen3-Reranker-0.6B` | Apache-2.0 | open | Purpose-built reranker, verified on the Hub 2026-12-07, 1.2 GB class | yes |
| `router` | LiteLLM Proxy | MIT | open | No GPU; belongs on Kubernetes, not NERV | yes |

Deliberately excluded:

- `google/embeddinggemma-300m` is `gated_manual` with the Gemma license. Fine on a laptop, poor default for a shared cluster where every member would need to accept terms.
- `Qwen/Qwen3-Omni-30B-A3B-Instruct` is `license: other` and does not fit a 20 GB card anyway.
- Any 30B or larger candidate, per section 2.

`[?]` Not yet checked: whether `Qwen/Qwen3-30B-A3B-AWQ` and `Qwen/Qwen3-VL-8B-Instruct-AWQ` exist as official quantized repos. Both returned 401 on the public API, which for the Hub means "no such repo" as often as "auth required". Test: `huggingface-cli download` with a token, or check the org's model list. Until then, fp8 or a locally produced AWQ is the plan for the vision lane.

---

## 4. Serving stack for NERV

### 4.1 The enabling change is still the container runtime

`[R]` Nothing GPU-capable can run on this cluster today, and the reason is the missing runtime rather than device discovery. `apptainer`, `docker`, `enroot`, `uv`, `pip` and `wget` are all absent while system Python is 3.9.25, and `/etc/subuid` and `/etc/subgid` are empty, so even rootless `podman` degrades to a single-user mapping. Device discovery is not the blocker: on a GPU worker the packaged `nvidia-cdi-refresh` units are enabled and active and publish `/var/run/cdi/nvidia.yaml`. So the stack below is **blocked on the container-runtime change** that adds `apptainer` to the Containerfile.

Once `apptainer` exists, the deployment unit is a `.sif` per backend, staged on **node-local NVMe** (`/var`, 915 GB per node, 846 GB free on misato). Not on `/shared`: `[V]` that is NFS over a link currently negotiating 1 GbE, and reading a 9 GB image across it is a multi-minute stall before the first token.

`[R]` `/etc` and `/` are transient (composefs, `centos-bootc:stream9`): edits made at runtime are lost at reboot, while files shipped in the image are restored. Config and units therefore belong in the repository under `nerv/etc/`, which the Containerfile copies in, not created by hand on a node. `/var` is the only persistent node-local space for mutable state, and model weights and the cache belong in `/var/lib/llm`.

### 4.2 Backend

| Layer | Choice | Reason |
|---|---|---|
| Inference | vLLM in a `.sif`, one process per GPU | Best-supported OpenAI-compatible server, PagedAttention for KV efficiency, per-GPU replica model matches the hardware |
| Alternative | SGLang | Viable for the same roles; pick one, do not run both |
| Audio | `faster-whisper` on CPU | 1.6 GB model, no reason to spend a GPU |
| Embeddings | `Qwen3-Embedding-0.6B` on CPU or a spare GPU | Small enough that CPU is acceptable under 2.4% cluster utilization |
| Routing, keys, quota | LiteLLM Proxy on Kubernetes | The baseline's two-cluster split: models on NERV, control plane on k8s, seam at the k8s ingress |

`[R]` Do not schedule inference inside Kubernetes. There are no GPUs in that stack and `nvidia.com/gpu` requests will never bind. For sharding, section 2 has the argument: multi-node tensor parallelism is technically available, but at three cards it costs replicas to buy context an 8B replica already provides, and the cluster's GPU-to-GPU fabric has not been measured. One card per node is the shape. A 32B model does not fit on one card at all.

### 4.3 Placement inside a hard ceiling of three GPUs

| Node | Role | GPU | What runs | Preemptible |
|---|---|---|---|---|
| shinji | always-on replica | 1 | Qwen3-14B-AWQ on vLLM, `--max-model-len 32768`, `--gpu-memory-utilization 0.90` | no |
| asuka | opportunistic | 1 | batch eval, embedding backfill, whisper jobs | yes |
| rei | opportunistic | 1 | same as asuka; also the vision lane when needed | yes |
| misato | controller, no scheduling | 0 | slurmctld + slurmdbd only | n/a |

`[V]` misato is schedulable today because `slurm.conf` uses `Nodes=ALL`. The partition change in this directory's PR set removes it, and keeps `NodeName=misato` because `slurmd` runs there and would otherwise fail to resolve its own name.

The always-on node exists so the public endpoint never returns 503. The other two yield to interactive work. That is a QOS and preemption configuration change, not a second scheduler.

### 4.4 Per-role launch shape

```
apptainer exec --nv --bind /var/lib/llm /var/lib/llm/vllm.sif \
  vllm serve /var/lib/llm/Qwen3-14B-AWQ \
    --served-model-name role.daily-driver \
    --max-model-len 32768 \
    --gpu-memory-utilization 0.90 \
    --kv-cache-dtype fp8 \
    --port 8000
```

`/var/lib/llm` is not one of Apptainer's default bind paths, so it has to be named explicitly; without `--bind` the command only works when the caller's working directory already exposes the path.

Notes that matter operationally:

- `--served-model-name` uses the **profile id**, not the model name. That is what makes a model swap invisible to clients, and it is the mechanical payoff of the schema in section 1.
- `--kv-cache-dtype fp8` halves KV per token. On the 14B that moves the memory ceiling from about 57k tokens to about 115k at the same weights, which the model's own 40,960-token configuration cap makes moot unless the cap is raised with YaRN. Measure agreement before trusting fp8 KV, per section 5.
- Pin `--max-model-len` explicitly. Leaving it at the model maximum lets vLLM size a KV pool that cannot be allocated and fail at startup with a confusing error.
- One process per GPU, no `--tensor-parallel-size` other than 1.

### 4.5 What can run now versus what needs a PR

| Capability | Now | Needs |
|---|---|---|
| Any GPU inference at all | impossible | the `feat/nerv-apptainer-runtime` PR, then a driver-visible canary on one node |
| CPU embeddings, CPU whisper | possible in principle, but no `pip` and Python 3.9 only | a venv in `/var`, or `uv` shipped in the image |
| Always-on replica protected from student jobs | impossible | the `fix/nerv-slurm-exclude-controller` PR plus a QOS decision that only an admin can make |
| Durable model cache | impossible | `/var/lib/llm` is created by the runtime PR; per-user `APPTAINER_CACHEDIR` provisioning is still an open admin decision |
| Public endpoint | nothing exists | k8s router plus the ingress seam, section 6 of the baseline |
| Accounting per user | disabled | a separate PR, and only after associations exist |

The first three rows are the ones this repository can change. The fourth is deliberately left open: the safe values for a shared cache directory need a provisioning mechanism the scheduler controls, not a `1777` parent that any user can pre-create as a symlink.

---

## 5. Open measurements

Carried forward from the baseline, plus what this document newly depends on.

| Question | Why it matters | How to settle it |
|---|---|---|
| Actual tok/s for Qwen3-14B-AWQ on this card | every latency claim here is a bandwidth estimate | one acceptance run, 200 tokens, 3 repetitions, record p50 and p95 |
| Whether fp8 KV is numerically safe for this model | fp8 KV doubles usable context, but changes results | compare 50 prompts at bf16 versus fp8 KV, measure agreement |
| Real NFS throughput | decides whether `.sif` and weights can ever live on `/shared` | `iperf3` to TrueNAS, plus a `dd` into `$HOME` versus `/var/tmp` |
| Whether `Qwen3-30B-A3B-AWQ` exists officially | the 401 is ambiguous | authenticated Hub query |
| Whether `/etc/krb5.keytab` is missing on rei and asuka | identity loss blocks per-user job isolation | `ls -l /etc/krb5.keytab` via `srun -w rei` |
| k8s to NERV L3 reachability | decides whether the router needs a tunnel | one probe from a pod to a node address |
| `acm-member-portal` auth library | decides OIDC versus device flow | read the repo |

---

## 6. What this document does not authorize

No deployment, no image build, no `sudo`, no change to `acm-uic/IaC`, no change to `slurm.conf`, and no request for a GPU on the shared cluster. Every change named here is a pull request for an administrator to review. Section 4.5 exists because the honest answer to "can we run this today" is no.
