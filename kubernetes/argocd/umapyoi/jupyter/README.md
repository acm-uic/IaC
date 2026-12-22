# JupyterHub setup details

JupyterHub runs on Umapyoi at `https://jupyter.umapyoi.acmuic.org`. Members sign in with their ACM AD account through Argo CD's Dex. Each user gets a separate server pod and home volume. Every member gets a CPU server. Members of the GPU groups can choose a server with a time-sliced GPU share instead.

The Argo CD application `jupyter` ([`Manifests/jupyter.yaml`](../Manifests/jupyter.yaml)) deploys the [zero-to-jupyterhub](https://z2jh.jupyter.org/en/4.5.0/) chart `jupyterhub` 4.5.0 into the `jupyter` namespace. It tracks main and auto-syncs.

## General configs

### Files

| File | Purpose |
| --- | --- |
| [`values.yaml`](values.yaml) | Helm values for the chart: proxy, hub, authentication, default user server, culling |
| [`kustomization.yaml`](kustomization.yaml) | Builds the `hub-config-d` ConfigMap from `hub-config/` and includes the route and the hub's API server policy |
| [`routes.yaml`](routes.yaml) | HTTPRoute from the internal Gateway to the chart's `proxy-public` Service |
| [`hub-apiserver-policy.yaml`](hub-apiserver-policy.yaml) | CiliumNetworkPolicy that lets the hub reach the Kubernetes API server |
| [`hub-config/10-oidc.py`](hub-config/10-oidc.py) | Reads the OAuth client secret from the hub's environment |
| [`hub-config/20-profiles.py`](hub-config/20-profiles.py) | CPU and GPU server profiles, and which groups can choose GPU |

The application has three sources. The chart reads `values.yaml` through the `$values` reference. The `jupyter/` folder is rendered with Kustomize because it contains `kustomization.yaml`. Kustomize applies only the ConfigMap, the HTTPRoute and the CiliumNetworkPolicy, so `values.yaml` and this README are never applied as manifests.

### Access and routing

JupyterHub is LAN-only. The HTTPRoute attaches to the `https` listener of `gateway-system/internal`, which terminates TLS with `umapyoi-wildcard-tls`. The Gateway accepts the route because the application labels the namespace `umapyoi.acmuic.org/lan-routes=true` through `managedNamespaceMetadata`. LAN ExternalDNS publishes the hostname in BIND. See the [shared Gateways README](../shared-gateways/README.md) for the allowed source ranges. Public DNS has no record for this hostname.

The chart's proxy Service is `ClusterIP`, so the Gateway is the only way in.

### Authentication

JupyterHub uses `GenericOAuthenticator` against the Dex server bundled with Argo CD. Dex checks the password against AD with its LDAP connector, so JupyterHub never talks to AD directly.

| Setting | Argo CD side ([`argocd/values.yaml`](../argocd/values.yaml)) | JupyterHub side ([`values.yaml`](values.yaml)) |
| --- | --- | --- |
| Client ID | `staticClients[].id: jupyterhub` | `client_id: jupyterhub` |
| Callback | `redirectURIs: https://jupyter.umapyoi.acmuic.org/hub/oauth_callback` | `oauth_callback_url`, same URL |
| Client secret | Secret `argocd/argocd-dex-jupyterhub`, key `clientSecret` | Secret `jupyter/jupyterhub-oidc`, key `clientSecret` |
| Username | `preferredUsernameAttr: sAMAccountName` | `username_claim: preferred_username` |
| Groups | `groupSearch` in `OU=ACMGroups`, `nameAttr: cn` | `auth_state_groups_key: oauth_user.groups` |

Both Secrets hold the same value and are created by hand. They are not in git. Argo CD resolves `$argocd-dex-jupyterhub:clientSecret` only from a Secret labeled `app.kubernetes.io/part-of=argocd`.

With `manage_groups: true`, the hub copies the user's AD groups into JupyterHub groups at every login.

| Group list | Groups | Effect |
| --- | --- | --- |
| `allowed_groups` | `ACMUsers`, `ACMComputeUsers`, `ACMLANAdmins` | Can sign in |
| `admin_groups` | `ACMLANAdmins` | JupyterHub admin (`/hub/admin`) |
| `GPU_GROUPS` in `20-profiles.py` | `ACMLANAdmins`, `ACMComputeUsers` | Can choose the GPU profile |

Each name must be the `cn` of a group in `OU=ACMGroups`. A user who joins a group must sign out and back in before the change applies.

### Hub configuration files

The chart runs every `*.py` file in `/usr/local/etc/jupyterhub/jupyterhub_config.d` in filename order, before `hub.extraConfig`. Kustomize packs `hub-config/` into the `hub-config-d` ConfigMap, and `hub.extraVolumes` mounts it at that path.

- Name files with a two-digit prefix (`10-`, `20-`) to control the order. List each new file under `configMapGenerator` in `kustomization.yaml`.
- The files share a namespace with the chart's config, so `c` is already defined. Do not add `c = get_config()`. In this namespace `get_config` is the chart's helper for reading Helm values.
- The hub reads these files only at startup. Restart it after a change syncs. Running user servers keep running.

```sh
k() { kubectl --context admin@umapyoi "$@"; }
k -n jupyter rollout restart deploy/hub
```

### Network policy

The chart creates a NetworkPolicy for user pods and Cilium enforces it.

| Rule | Value | Effect |
| --- | --- | --- |
| `nonPrivateIPs` | `true` | Users can reach the internet: PyPI, GitHub, conda and uv downloads |
| `privateIPs` | `false` | Users cannot reach the LAN or other cluster services |
| `cloudMetadataServer` | `false` | `169.254.169.254` is blocked |

`singleuser.cloudMetadata.blockWithIptables` is `false`. The chart's default adds a privileged iptables init container to every user pod. The NetworkPolicy already blocks the metadata address, and the init container would need privileges the `jupyter` namespace does not grant.

The hub needs the Kubernetes API to create and watch user pods. The chart's hub NetworkPolicy allows private IP ranges with `ipBlock` rules, but Cilium does not apply CIDR rules to node IPs, and the Talos API server listens on the control-plane nodes' host network. [`hub-apiserver-policy.yaml`](hub-apiserver-policy.yaml) allows the hub's egress to Cilium's `kube-apiserver` entity. It only adds an allow rule, so the hub's other egress is still limited by the chart's policy. Without it, spawns fail after `startTimeout` and the hub log shows `Reflector with key ('pods', 'jupyter') failed to start` with a `TimeoutError`.

## Environment specs

### Server profiles

The CPU profile comes from `singleuser` in `values.yaml`. The GPU profile overrides it in `20-profiles.py`. Members outside `GPU_GROUPS` see no profile choice and get the CPU server.

| | CPU (default) | GPU |
| --- | --- | --- |
| Image | `quay.io/jupyter/scipy-notebook:latest` | `quay.io/jupyter/pytorch-notebook:cuda12-2026-12-14` |
| Pull policy | `Always` (tag is unpinned) | `IfNotPresent` (tag is pinned) |
| CPU guarantee / limit | 1 / 2 | 1 / 8 |
| Memory guarantee / limit | 2G / 4G | 2G / 16G |
| GPU | None | `nvidia.com/gpu: 1` |
| Placement | Any node | Nodes labeled `nvidia.com/gpu.present=true` |
| Runtime class | Default | `nvidia` |

The GPU operator time-slices each physical GPU into four `nvidia.com/gpu` units (the `ts-4` config in [`nvidia-operator/`](../nvidia-operator/)). A GPU server gets one unit. Units on the same GPU share its VRAM, with no memory isolation.

All servers open JupyterLab (`defaultUrl: /lab`). The first start on a node can take several minutes while the image is pulled, so `startTimeout` is 900 seconds. The continuous image puller keeps the CPU image cached on every node. The GPU image is not pre-pulled.

To update the GPU image, change `GPU_IMAGE` to a newer date tag and restart the hub. Choose `cuda12-` or `cuda13-` from the CUDA version that `nvidia-smi` reports on the GPU nodes.

### Storage

Each user gets a PersistentVolumeClaim `claim-<username>` on `ceph-rbd`, mounted at `/home/jovyan`. Only the home directory survives a server restart. Packages installed into the image's conda environment are lost when the server stops.

| Setting | Value |
| --- | --- |
| Initial size | 25Gi |
| Storage class | `ceph-rbd` (expansion allowed, reclaim policy `Delete`) |
| `/dev/shm` | Memory-backed, 1Gi, counted against the memory limit |

`capacity` applies only to volumes created after a change. To grow an existing volume, patch its claim and have the user restart their server from the Hub Control Panel. Volumes can grow but cannot shrink.

```sh
k -n jupyter get pvc
k -n jupyter patch pvc claim-<username> -p '{"spec":{"resources":{"requests":{"storage":"50Gi"}}}}'
```

> [!WARNING]
> Deleting a `claim-<username>` PVC permanently deletes that user's home directory from Ceph.

Inside the container every user runs as `jovyan`, the Jupyter Docker Stacks user. The real username is in `$JUPYTERHUB_USER`.

### User environments

Users manage their own Python environments inside their home directory. `python -m venv ~/venvs/<name>` and uv projects both persist, and so do uv's cache and the Pythons it downloads under `~/.local`. To use an environment as a notebook kernel:

```sh
pip install ipykernel
python -m ipykernel install --user --name <name> --display-name "Python (<name>)"
```

### Idle culling

A server with no activity for one hour is stopped (`cull.timeout: 3600`). The culler checks every 10 minutes (`cull.every: 600`), so an idle server stops between 60 and 70 minutes after its last activity. This also frees GPU shares that idle GPU servers hold.

### Scheduling

`scheduling.userScheduler` is disabled, so the default Kubernetes scheduler places user pods. The chart's user scheduler packs pods onto as few nodes as possible, which only helps autoscaling clusters. `prePuller.hook` is disabled so that Argo CD syncs do not wait for image pulls.

## First deployment

Created the client Secret in both namespaces **before** the Dex change reaches main. Dex fails to load its configuration if `argocd-dex-jupyterhub` is missing, and that would also break Argo CD's own AD login.

Check the GPU prerequisites.

```sh
k get runtimeclass nvidia
k get nodes -L nvidia.com/gpu.present
```

After the merge syncs, restart Dex if it has not loaded the new client, then confirm the issuer.

```sh
k -n argocd rollout restart deploy/argocd-dex-server
curl -fsS https://argocd.umapyoi.acmuic.org/api/dex/.well-known/openid-configuration
```

## Verification and troubleshooting

Sign in as a member of `ACMLANAdmins` and check the following.

1. `/hub/admin` lists the user with their AD groups.
2. The spawn page offers CPU and GPU.
3. In a GPU server terminal, `nvidia-smi` shows a GPU and `python -c "import torch; print(torch.cuda.is_available())"` prints `True`.
4. In any server terminal, `curl -m 5 https://pypi.org/simple/` succeeds and `curl -m 5 https://172.25.9.31` times out. This confirms Cilium enforces the chart's NetworkPolicy.

| Symptom | Likely cause |
| --- | --- |
| Hub pod restarts with `KeyError: 'OAUTH_CLIENT_SECRET'` | `jupyter/jupyterhub-oidc` is missing |
| Spawn fails after 900 s, hub log shows `Reflector … failed to start` and `TimeoutError` | The hub cannot reach the API server. Check that `hub-apiserver-policy.yaml` is applied and its selector matches the hub pod |
| Dex shows "Invalid redirect_uri" | Callback URL differs between the two values files |
| Hub logs show `invalid_client` during login | The two Secret copies differ, or Dex has not reloaded |
| Every user gets 403 after login | The groups list is empty or the names do not match `allowed_groups` |
| GPU server stays Pending | No free `nvidia.com/gpu` unit, or the node label is missing |
| GPU server fails to start with a runtime class error | RuntimeClass `nvidia` does not exist |

To see which groups the hub receives, temporarily set `allow_all: true` under `GenericOAuthenticator` and sign in. Then read the groups on `/hub/admin`. Remove `allow_all` afterward.

```sh
k -n jupyter logs deploy/hub
```
