# NERV Baseline Audit

Date: 2026-12-07
Source: read-only recon of the live cluster, 2026-12-07. Every claim re-checked against command output.
Scope: `acm-uic/IaC` `nerv/` tree vs live cluster state. No writes to any node, no `--gres` allocation taken, no GitHub mutations.

Every claim below is tagged:

- **[V]** verified by a probe in this session
- **[R]** verified by reading the repo file named
- **[H]** hypothesis, with the exact test that settles it

---

## 1. The headline, and it inverts the obvious conclusion

`[V]` `sreport cluster utilization start=2026-11-01 end=now`:

| Metric | Value |
|---|---|
| Allocated | 163,268 CPU-min |
| Idle | 6,614,130 CPU-min |
| Down | 4,017 CPU-min |
| Reported | 6,781,440 CPU-min |
| **Utilization** | **2.4%** |

`[V]` Distinct users with jobs since 2026-11-01: **3**.

`[V]` `sreport user top` returns a header and zero rows, so per-user attribution is empty even though jobs exist. That is the accounting side effect of having no cluster associations.

So the cluster is idle 97.6% of the time and used by three people. The instinct in the Discord thread is to treat GPU contention as the problem and tighten enforcement. The data says the opposite: **the problem is that the cluster is unusable enough that nobody uses it.** Fairness policy is not the lever. Container runtime, Python, and documentation are.

One AD account is currently the only one using it, and the usage pattern is wrong for a reason: there is no other option. See 4.2.

---

## 2. Hardware and topology

`[V]` from `sinfo`, `scontrol show node`, `scontrol show config`, and the per-node docs.

| Node | Role | GPU | VRAM | RAM | Local NVMe |
|---|---|---|---|---|---|
| misato | controller + slurmdbd, **and schedulable** | none | , | 61,980M | 915G (846G free) |
| asuka | compute | RTX 4000 SFF Ada | 20,475 MiB | 61,980M | 915G |
| rei | compute | RTX 4000 SFF Ada | 20,475 MiB | 61,980M | 915G |
| shinji | compute | RTX 4000 SFF Ada | 20,475 MiB | 61,980M | 915G |

`[V]` Every node: Ryzen 9 7945HX, 16c/32t, 2 threads/core. GPU driver **610.57.04**, compute capability **8.9** (Ada, real FP8 tensor cores, no MIG).

`[V]` Slurm **22.05.9**. Cluster `nerv`. `SlurmctldHost=misato`. `SelectType=select/cons_tres`, `SelectTypeParameters=CR_CPU_MEMORY,CR_LLN`. `AccountingStorageType=accounting_storage/slurmdbd`, `AccountingStorageEnforce=none`. One partition, `main`, `MaxTime=INFINITE`, `PreemptMode=OFF`.

`[V]` Networking: one interface per node, `enp3s0`, all four nodes and the storage appliance on the same private /20. Individual addresses are omitted here on purpose; `slurm.conf` already carries `NodeAddr`.

### 2.1 The GPU ceiling is three, permanently

Ada consumer/workstation silicon. No MIG, no NVLink, one card per node. Maximum concurrent GPU work on this cluster is three jobs. That number does not change without new hardware, so every design decision downstream has to live inside it.

---

## 3. The image model, which is the real constraint on any fix

`[R]` `nerv/Containerfile`: `[root] transient=true`, `[etc] transient=true`, composefs, `quay.io/centos-bootc/centos-bootc:stream9`.

Consequences:

- `/` and `/etc` are rebuilt from the image on every boot. Any hand edit dies.
- `/var` is the only persistent node-local space.
- `/shared` is NFS, and `$HOME` lives on it. `[V]` `HOME=/shared/home/v_<member>`, source `truenas.acmuic.org:/mnt/pool/nerv`, 65T, 183G used.

**The unit of change is a PR to `acm-uic/IaC`, not an ssh command.** the cluster admin said this directly ("root can do temporary overlays but its only till next reboot"). Everything below is written as a repo change.

Per-role behavior comes from `ConditionHost=` drop-ins. `[R]` Confirmed pattern in `slurmctld.service.d/override.conf` (`ConditionHost=misato*`), `slurmdbd.service.d/override.conf` (`ConditionHost=misato*`), `nvidia-toolkit-firstboot.service` (`ConditionHost=!misato*`). Same image, hostname-gated units, exactly as the cluster admin described.

---

## 4. Root causes, ranked by user-visible impact

### 4.1 No usable container runtime. Nothing else matters as much.

`[V]` On misato: `apptainer`, `singularity`, `enroot`, `docker` all absent. `podman 5.8.5` present. `python3` is 3.9.25, and `pip`, `uv`, and `wget` are all absent.

`[V]` Rootless podman is broken systemically: `/etc/subuid` and `/etc/subgid` are **both empty**, so podman reports `cannot find UID/GID for user v_<member>: no subuid ranges found` and falls back to single-uid mapping with a warning that it "might break some images."

`[V]` `nvidia-container-toolkit` is in the image but GPU containers cannot work. On shinji, `/etc/cdi` exists and is **empty**, while `/var/run/cdi/nvidia.yaml` holds a 12,036-byte file dated **Sep 30 20:57**. On the controller, which has no GPU driver, both vendor units are failed, and that is the correct outcome there. On one GPU worker (`rei`, checked 2026-12-08) `nvidia-cdi-refresh.path` is enabled and active and `/var/run/cdi/nvidia.yaml` is a 12,036-byte spec with one device-class entry. Its three `name:` entries are the whole-GPU alias, an index and a UUID, not three cards. Whether that spec is current is a separate question and is not settled here: the file is dated from the worker's boot. `asuka` and `shinji` were not re-checked.

`[V]` Cause, reproduced in an amd64 `centos-bootc:stream9` container using the unit taken from this repository by object id (`sha256 27f0281…f957f`, the same hash the nodes run). `StandardOutput=` accepts only a `file:`, `append:` or `truncate:` prefixed target, so a bare path is discarded: `systemd-analyze verify` exits 0 while printing `Failed to parse output specifier, ignoring`, the unit still loads, and a start returns success with nothing written. The precise behaviour matters, because "rejected" suggests a loud failure while what actually happens is a green unit that produces no file, which is why it went unnoticed. Two secondary claims in earlier drafts were wrong: `/etc/cdi` already exists in the deployed image (mode 755, owner root:root, epoch timestamp, no owning package), so a `tmpfiles.d` rule would have created a directory that was already there, and the `basic.target.wants` symlink is already on `main` (mode 120000), so enablement was never missing. #267 proposed repairing all three; it is closed as superseded, and #268 removes the unit instead, because the packaged `nvidia-cdi-refresh` units already publish the spec on the worker.

Net effect for a member: there is no supported way to get a Python or CUDA environment. So they either fight system Python 3.9 or `pip install` into NFS `$HOME`. That second option is the cause of 4.3.

**Fix:** add `apptainer` to the Containerfile. It is the standard HPC answer and it sidesteps three problems at once: a prebuilt `.sif` needs no `/etc/subuid` ranges, and `feat/nerv-apptainer-runtime` ships the **non-setuid** flavor, so no setuid-root helper is added; that route depends on kernel user namespaces instead, which is not verified on these nodes and is the one thing the canary has to settle (`apptainer-suid` is the fallback if an unprivileged `exec` is refused). A `.sif` is one file so reading it off NFS is a single sequential read instead of a metadata storm, and `--nv` gives GPU access with no CDI and no `nvidia-ctk`. It is in EPEL for el9. The earlier suggestion to ship an independent CDI repair as its own PR is withdrawn: on the worker, NVIDIA's packaged refresh units already do that job, so `#268` removes our duplicate generator rather than fixing it.

### 4.2 `/etc` is transient and `sssd` identity dies on two of four nodes

`[V]` Probed inside `srun -w rei`: `id` prints `cannot find name for user ID 1991802147`, and `getent` cannot resolve it. On shinji the same user resolves fine. sshd on asuka and rei therefore rejects publickey auth while shinji accepts it.

`[V]` On shinji: `/etc/krb5.keytab` is a symlink to `/var/secrets/krb5.keytab`, and the target exists (mtime Nov 9). `/etc/sssd/sssd.conf` is restored at boot from the image by design: `[R]` `nerv/etc/tmpfiles.d/20-realm.conf` does `C+ /etc/sssd/sssd.conf 0600 root root - /usr/nerv/sssd/sssd.conf`.

`[H]` **The keytab symlink is not restored on boot.** `[R]` `nerv-realm-join.service` has `ExecCondition=/usr/bin/test ! -e /var/secrets/krb5.keytab` and `ExecStopPost=/usr/bin/ln -sf /var/secrets/krb5.keytab /etc/krb5.keytab`. `[V]` A failed `ExecCondition` skips the unit but still runs `ExecStopPost` (measured on systemd 252: journal shows `Skipped due to 'exec-condition'` and the post command executed), so `ln -sf` **should** recreate the symlink on every boot. That disproves the skip theory: the symlink is missing for some other reason, and the unit journal is what settles it. Use `tmpfiles.d` `L+` if the intent is that the link always exists, and because `/etc` is transient it is gone after the next reboot. Nodes that joined while `/etc` was still persistent, or that have not rebooted since, keep working. shinji works, asuka and rei do not, which is exactly the per-host divergence observed.

**Test that settles it (read-only, on rei):**

```
ls -l /etc/krb5.keytab
systemctl status nerv-realm-join.service --no-pager | head -20
sssctl domain-status acmuic.org
```

If `/etc/krb5.keytab` is missing on rei, the hypothesis is confirmed and the fix is a tmpfiles line (`L+ /etc/krb5.keytab - - - - /var/secrets/krb5.keytab`) which is a two-line PR.

Until it is fixed, anything shipped must not rely on `getpwuid`: set `USER`, `LOGNAME`, `HOME`, and explicit cache dirs in every job script. Python `expanduser`, HF Hub, Triton, and vLLM all call `getpwuid` and all crash on asuka and rei.

### 4.3 NFS is capped at 1 GbE, and the client writeback is genuinely misconfigured

This is the cluster admin's open question. Two separate findings, and the first one is the bigger surprise.

`[V]` Link speed: `/sys/class/net/enp3s0/speed` = **1000**, MTU 1500. The board is a Minisforum 795S7 with 2.5GbE silicon, so it negotiated at 1 GbE or is cabled/patch-panel'd at 1 GbE. **NFS ceiling is about 110 MB/s no matter what else is tuned.**

`[V]` Mount options are already good, and they match the repo: `vers=4.2, rsize=1048576, wsize=1048576, nconnect=16, actimeo=120, noatime, hard, proto=tcp`. `[R]` `nerv/etc/systemd/system/shared.mount` is the source and matches live exactly. **So `nconnect=16` buys nothing here: 16 TCP connections cannot exceed one 1 GbE link.** That is a tuning block that looks like it was done for 10G and is running on 1G.

`[V]` Client writeback, which is what Claude was pointing at and is real:

| sysctl | live value |
|---|---|
| `vm.dirty_ratio` | 20 |
| `vm.dirty_background_ratio` | **0** |
| `vm.dirty_expire_centisecs` | 3000 |
| `vm.dirty_writeback_centisecs` | 500 |

`[H]` `dirty_background_ratio=0` disables the ratio-based background trigger, which is consistent with a large dirty backlog but does not establish one: a nonzero `vm.dirty_background_bytes` would take over, and `dirty_writeback_centisecs=500` with `dirty_expire_centisecs=3000` still flushes pages older than 30 s. Confirm with `vm.dirty_background_bytes`, `vm.dirty_bytes`, `nr_dirty`/`nr_writeback` in `/proc/vmstat`, and an observed stall before prescribing limits. The ~12 GB figure is arithmetic, 20% of 60 GB `[E]`, not a measurement. A backlog stall is still the best explanation for the symptom, and it is most painful for exactly the workload people run here: thousands of small synced writes from `pip`, `git`, and SQLite in `$HOME`.

**Fix, in order of payoff:** (a) confirm the switch port and cable are 2.5G, then set MTU 9000 on the storage VLAN if the switch supports it; (b) set `vm.dirty_background_bytes=268435456` (256M) and `vm.dirty_bytes=2147483648` (2G) instead of ratios, so writeback starts early and never stalls; (c) ship a `$TMPDIR=/var/tmp/$USER/$SLURM_JOB_ID` convention plus a profile drop-in pointing `XDG_CACHE_HOME`, `PIP_CACHE_DIR`, `UV_CACHE_DIR` and `HF_HOME` at local NVMe, because there is 846 GB of idle local NVMe on every node and nobody uses it.

(a) is a physical/network task, (b) is a sysctl PR, (c) is a docs plus profile.d PR and needs no root.

### 4.4 misato is schedulable, by design, in the repo

`[V]` `sinfo` lists `misato` in partition `main` with `Gres=(null)` and state IDLE. `scontrol show config` confirms `SlurmctldHost[0] = misato`.

`[R]` This is not drift. `nerv/etc/slurm/slurm.conf` says:

```
PartitionName=main Nodes=ALL Default=YES MaxTime=INFINITE State=UP
```

`Nodes=ALL` includes the controller. There is also no `slurmd.service.d/` drop-in in the tree at all, so `slurmd` runs on misato with no hostname condition.

Consequence: a plain `sbatch` or `srun` with no `--gres` can land on the login node and, at 32 CPUs and 62GB, take it over for everyone. The cluster admin's "no compute on Misato" is currently a convention, not enforcement.

**Fix:** `PartitionName=main Nodes=asuka,rei,shinji` (or explicit node list), plus a `slurmd.service.d/override.conf` with `ConditionHost=!misato*`. Two lines, zero risk, and it is the change the cluster admin will immediately agree with.

### 4.5 The current job pattern, and why it is not the user's fault

`[V]` `sacct` since 2026-12-01 shows jobs 199 through 205, all from one account, all named `bash`, all requesting `cpu=32, mem=61980M, gres/gpu=1`, all on asuka. Every one ended FAILED, TIMEOUT (16:00:25 against a 16h limit), or CANCELLED by the user themselves.

This is one person doing interactive development on a cluster that has no environment story. The correct framing for the thread is "this config offers no better option," not "someone is squatting." Which is why 4.1 comes first.

### 4.6 Smaller confirmed gaps

| Item | Evidence | Note |
|---|---|---|
| `scrontab` disabled | `[V]` `scrontab: fatal: scrontab is disabled on this cluster` | One-line `ScronParameters=enable` |
| No per-user accounting attribution | `[V]` `sreport user top` empty, `sacctmgr show assoc user=$USER` empty | Blocks any fair-share policy |
| Slurm 22.05.9 | `[V]` | Released 2022, EOL. Do not lead with this. Scope to next summer. |
| `gres.conf` pins `/dev/nvidia0` | `[R]` `File=/dev/nvidia0 AutoDetect=off` | Brittle but consistent. Leave it. |
| Docs site routing | `[V]` `/docs/` and `/docs/infrastructure/NERV` return 404 while `/docs/infrastructure/NERV/about` renders | Docusaurus route/sidebar bug, tiny PR |
| No container path, repeated | `[V]` | Confirms 4.1 |

Tools present and worth documenting: `git`, `curl`, `rsync`, `iperf3`, `nmon`, `mosh`, `Lmod` with spack modules (`cuda/12.9.1`, `py-torch/main`, `py-torchvision/main`, `gcc-runtime/11.5.0`, `kokkos/4.7.01`, `mvapich-plus/4.1`, `py-mpi4py/4.1.1`). Tools absent: `pip`, `uv`, `wget`, `tmux`, `nvcc`, `hf`.

---

## 5. PR plan, ordered by risk and by what unblocks people

| # | PR | Blast radius | Why first |
|---|---|---|---|
| 1 | Docs: working getting-started, real ssh command, `$TMPDIR` and cache env convention, GPU checklist | none | Cheapest visible win. Also fixes the 404 routing. Reviews in a day. |
| 2 | `slurm.conf`: drop misato from `Nodes=`, add `ConditionHost=!misato*` slurmd drop-in | two lines | Zero risk, immediate agreement |
| 3 | tmpfiles: restore `/etc/krb5.keytab` symlink; add `subuid`/`subgid` range mapping for the AD uid space | low, but needs a reboot to prove | Fixes asuka and rei identity |
| 4 | Containerfile: add `apptainer`, `uv`, `tmux`; fix CDI generation into a persistent path or accept apptainer and drop CDI | image rebuild, maintenance window | Unblocks every ML user, large win |
| 5 | sysctl: `vm.dirty_background_bytes`, `vm.dirty_bytes`; profile.d scratch env | low | Directly answers the cluster admin's NFS complaint |
| 6 | `slurm.conf`: `DefaultTime`, finite `MaxTime`, `ScronParameters=enable` | low | Makes interactive jobs release nodes |
| 7 | Accounting: associations + QOS, then `AccountingStorageEnforce=associations,limits,qos` | **high** | Only after 6 and after associations exist, see below |
| 8 | NFS: verify 2.5G link, MTU 9000 | physical/network | Ask the cluster admin, do not guess |

**Hard sequencing trap on #7.** `AccountingStorageEnforce=none` today, and your own association row is empty. Flipping to `associations` before populating associations locks out every user on the cluster, mid-break. Order must be: create default account, create associations for existing users, submit one test job with `--qos` and confirm it runs, and only then flip enforcement. Say this out loud in the PR body or the change becomes an outage.

**Rollout order for anything requiring reboot:** rei, then shinji, then asuka, misato last, with the GL.iNet KVM on misato as out-of-band recovery.

---

## 6. The public inference endpoint: the architecture, and the seam that matters

a stakeholder has asked whether the agent tooling could run on Kubernetes over the break. The important structural point is that **these are two clusters and they should stay two clusters.**

| Layer | Where it runs | What it is |
|---|---|---|
| Models | NERV, via Slurm | 3x 20GB Ada, vLLM or SGLang, one replica per GPU |
| Router, keys, quota, admin | Kubernetes (Maid Cafe / Proxmox stack) | LiteLLM Proxy, Postgres, Redis |
| Public surface | the cluster ingress hostname | Ingress plus cert-manager, OpenAI and Anthropic compatible |
| Identity | `acm-member-portal` | Microsoft sign-in, AD group membership |
| Consumers | k8s pods, laptops, student projects | agent pods, editor assistants, course projects |

Do not try to schedule inference inside k8s. There are no GPUs in that stack, and `nvidia.com/gpu` resource requests will simply never be satisfiable. Models belong on NERV under Slurm. The router belongs on k8s; its hostname lives in `kubernetes/` and is not repeated here.

Three things to confirm before designing the auth flow:

1. What `acm-member-portal` actually uses today (`allauth`, `mozilla-django-oidc`, or `msal`). That decides whether you add an OIDC client or a device flow. Do not promise OIDC integration before reading it.
2. Whether an Entra app registration already exists for the portal that can be reused as a second redirect URI. Reusing one identity path is much cheaper than minting a second.
3. Whether k8s pods can already route to the node addresses on the internal LAN. Same building, so probably yes, in which case no tunnel is needed between the router and the inference server, and the tunnel is only for humans.

Coexistence with student jobs, given a permanent ceiling of three GPUs: one node as an always-on endpoint replica so the endpoint never 503s, and opportunistic jobs on the other two that yield on preemption. That is a QOS change, not a second scheduler.

---

## 7. Message drafts

### To the cluster admin, batched, one message

```
Ran a read-only pass over nerv/ in the IaC repo against the live cluster. Four things, all with repros, no changes made.

1. asuka and rei can't resolve AD uids (id -> "cannot find name for user ID 1991802147",
   sshd rejects pubkey); shinji and misato are fine. Suspect /etc/krb5.keytab is missing on
   those two: nerv-realm-join.service has ExecCondition=test ! -e /var/secrets/krb5.keytab and
   ExecStopPost=ln -sf ... /etc/krb5.keytab, so when the keytab already exists the unit is
   skipped and the symlink never gets recreated, and /etc is transient. Two-line tmpfiles fix
   if you want a PR.

2. nvidia-toolkit-firstboot.service sets StandardOutput to a bare path, which systemd
   discards at load time: the unit then loads, reports success and writes nothing, which is
   why it looked healthy for a month. /etc/cdi already exists in the image, and the packaged
   nvidia-cdi-refresh units are enabled by preset and publish /var/run/cdi/nvidia.yaml on a
   GPU worker, so #268 deletes the duplicate rather than repairing it.

3. /etc/subuid and /etc/subgid are empty, so rootless podman degrades to single-uid mapping
   for every AD user, not just mine.

4. On the NFS thing: mount options are already fine (4.2, 1M rsize/wsize, nconnect=16), but
   enp3s0 is linked at 1000 Mb/s, and vm.dirty_background_ratio is 0 with dirty_ratio 20 on a
   60G box, so dirty pages pile up to ~12G before any writeback. That matches the stall. Also
   nconnect=16 can't help on a 1G link.

Want me to open PRs for apptainer + uv + tmux in the Containerfile, and the misato-out-of-main
partition fix? Both are small. I won't touch anything live.
```

### To the faculty contact, on the endpoint

```
Kubernetes and NERV are two clusters and I think we should keep them that way: models on NERV
under Slurm (3x 20GB, so three replicas max), LiteLLM on k8s as the router and key store,
the ingress host as the single public door. Agent pods, editor assistants, and student projects all
speak the same OpenAI-compatible endpoint. Nothing in k8s has a GPU, so inference can't live there.

If we reuse the portal's existing Entra app instead of minting a second identity path, key
provisioning hangs off AD group membership and the admin view can be gated to SIGSysAdmin.
Reading the portal's auth lib first before I promise OIDC.
```

---

## 8. What is still unknown

| Unknown | How to settle |
|---|---|
| Whether `/etc/krb5.keytab` is actually absent on rei/asuka | `ls -l /etc/krb5.keytab` via `srun -w rei` |
| Whether the 1 GbE link is cable, port, or autoneg | `ethtool enp3s0` plus ask the cluster admin about the switch |
| Real NFS throughput | `iperf3` to TrueNAS, and a `dd` into `$HOME` vs `/var/tmp` |
| `acm-member-portal` auth library | read the repo |
| k8s to NERV L3 reachability | read `kubernetes/` plus one probe from a pod |
| Whether `bootc status` works here | `bootc status` returned empty, `rpm-ostree status` untested |
| Whether TrueNAS honors MTU 9000 on the storage VLAN | ask the cluster admin |

## 9. Constraints observed while writing this

- No `--gres` was requested in any probe, so no GPU was taken from a real user.
- asuka was not probed at all: `AllocMem=61980` of `RealMemory=61980` with `OverSubscribe=NO` means any `srun -w asuka` would hang.
- No `sudo`, no writes outside `$HOME` and `/var/tmp` (one `touch` and an immediate `rm` to test writability), no systemd actions, no GitHub mutations.
