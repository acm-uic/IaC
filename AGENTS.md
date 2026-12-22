# AGENTS.md

Guidance for AI agents working in this repository. The human overview is `README.md`. Subsystem runbooks are linked below. When this file and a runbook disagree, the more specific runbook wins; fix this file in the same change.

## 1. What this repo is

Infrastructure as Code for ACM@UIC: Azure, on-prem Proxmox, Kubernetes (Umapyoi cluster), NERV HPC, and Ansible. It is a monorepo. Top-level folders are technologies; projects and stacks sit below them. Production Argo CD apps reconcile from `main`.

| Path | Contents | Tooling |
| --- | --- | --- |
| `azure/terraform/stacks/` | `acm-general`, `frp-gateway`, `sysadmin-demo`, `vault-injector` | Terraform, azurerm |
| `proxmox/terraform/stacks/` | `maid-cafe-k8s`, `github_worker` | OpenTofu, `bpg/proxmox` `0.116.1` |
| `proxmox/README.md`, `proxmox/maid-cafe/rados-gateway.md` | Host setup and service notes | Docs |
| `kubernetes/terraform/stacks/` | `1_k8s_cluster_setup`, `acm-member-portal` | Terraform, `TF_WORKSPACE=prod` in CI |
| `kubernetes/argocd/umapyoi/` | Production Argo CD: `Manifests/`, `iac.yml`, `argocd/`, `frp-client/`, `bind-lan/`, `shared-gateways/`, `ceph-csi-operator/`, `cilium/`, `cert-manager/`, `external-dns/`, and others | Argo CD, Helm, Kustomize, Gateway API |
| `kubernetes/argocd/stacks/` | Other Argo CD apps (e.g. `argocd`, `vault-secrets-operator`, `arc-runners-k8s`, `traefik`, `vaultwarden`; 24 stacks in total) | Argo CD |
| `kubernetes/talos/` | Talos notes (`CMD.md`) | Talos |
| `helm_charts/jira/` | Custom chart | Helm |
| `nerv/` | NERV HPC as a bootc image: `Containerfile`, `makefile`, `etc/`, `usr/`, `crypt/` | bootc, podman, SOPS, Vault |
| `raspberrypi/ansible/playbooks/` | Ansible | Ansible |
| `images/iac-runner/` | Runner image for IaC workflows | Docker |
| `.github/workflows/`, `.github/scripts/` | CI/CD and CI helper scripts | GitHub Actions |
| `shell.nix`, `.envrc` | Dev shell (`use nix`) | Nix |

Read the nearest `README.md` before changing a stack. Key runbooks:

- `azure/terraform/stacks/frp-gateway/`: `README.md`, `OPERATIONS.md`, `VALIDATION.md`, `COST.md`
- `kubernetes/argocd/umapyoi/bind-lan/README.md` and `shared-gateways/README.md`: LAN DNS, Gateway listeners
- `proxmox/terraform/stacks/maid-cafe-k8s/README.md`: guest inventory and adoption
- `kubernetes/terraform/stacks/1_k8s_cluster_setup/README.md`: bootstrap
- `nerv/README.md`, `nerv/NOTES`: bootc workflow

## 2. Safeguards

1. **Merging to `main` deploys.** `kubernetes/argocd/umapyoi/iac.yml` syncs `kubernetes/argocd/umapyoi/Manifests` with `automated`, `prune: true`, `selfHeal: true`. Its project is `default`. The `frp-client` app (`Manifests/frp-client.yaml`) also syncs automatically with pruning. Merged manifests apply without a human gate, and removed files are pruned. Review them as production changes. Multi-PR rollouts have a documented order in the runbooks; don't merge out of order.
2. **Terraform/OpenTofu applies follow reviewed plans.** Don't run `apply`, `destroy`, `import`, `state rm`, `state mv`, `force-unlock`, or select the `prod` workspace against real backends from a local machine unless the user asks for that exact command. Plan review is the default.
3. **Never hand-edit or download remote state.** Azure backends use `acmhybridstore` / `acm-terraform-state`. Don't download, restore, or overwrite `*.tfstate` files. Use `removed`/`import` blocks or a reviewed `state mv`.
4. **Never commit secrets.** No plaintext keys, tokens, kubeconfigs, passwords, or decrypted SOPS content. Secrets come from GitHub Actions secrets/vars, Vault (`vault.acmuic.org`), SOPS, or Vault Secrets Operator. Scan diffs before proposing a commit.
5. **Don't print secret values.** When reading configs, print key names or redact values, e.g. `sed -E 's/=.*/=<redacted>/'`.
6. **Don't disable safety checks to get green.** No `-target`, `checkov:skip`, removing `prevent_destroy`, flipping `removed { destroy = false }`, changing `cancel-in-progress`, or renaming status checks to unblock a change without a stated reason in the PR.
7. **Ask before production-impacting commands**: `make latest` / `make test` in `nerv/` (pushes images and reboots nodes), `bootc upgrade && reboot`, `kubectl apply|delete` or `helm upgrade` against production, DNS record changes, and changes to Proxmox guests (VMIDs, storage, HA) or to `kube-system` / `gateway-system` resources.
8. **Keep the status check name `Plan safety regression tests` stable.** The Maid Café plan workflow notes that branch protection depends on it.
9. **Don't commit or push unless the user asks.**
10. **Don't edit other people's SOPS/tfvars/secret files** (`enc.yml`, `.sops.yaml`, `configuration/*.tfvars`) without asking.
11. **Stay in your stack.** An agent MUST NOT create, edit, delete, or run commands against files outside its working directory's stack without the user's explicit approval. A stack is the directory the agent was started in, e.g. `nerv/`, `azure/terraform/stacks/frp-gateway/`, or `kubernetes/argocd/umapyoi/`. Examples: an agent in `nerv/` must not edit `kubernetes/**/*.yaml`; an agent in `kubernetes/argocd/umapyoi/` must not edit `proxmox/`. Read-only lookups for context are allowed, but any change outside the stack is not. To make a cross-stack change, the agent MUST stop, state the file(s), the change, and why the change is needed for this task, and ask. It proceeds only if the user approves that specific change. Approval covers only the change described; a new change needs a new approval. Record approved cross-stack changes in the agent log.

## 3. Conventions by subsystem

### Terraform / OpenTofu
- Each stack is a root module with a `backend "azurerm"` block (in `backend.tf` or `providers.tf`), `providers.tf`, `variables.tf`, `outputs.tf`, and `configuration/<env>.tfvars`. Keep existing `required_version` and provider pins; don't upgrade them incidentally. Pins differ between stacks: `acm-general` pins azurerm `4.9.0` and `azuread` `3.0.2`; `frp-gateway` uses `~> 4.81.0`.
- Workspace: `maid-cafe-k8s` is applied in workspace `prod` (`tofu workspace select prod` in the apply workflow); `acm-member-portal` uses `TF_WORKSPACE: prod`.
- State keys are per stack and must be read from each `backend` block. They are not always the stack name (`umapyoi-frp-gateway.tfstate`).
- Renaming a resource label needs a `moved` block or `state mv`. Renaming a file alone changes nothing (`maid-cafe-k8s/README.md`).
- `lifecycle.prevent_destroy` and `removed { destroy = false }` are deliberate. Read the comment before changing them.
- Mark sensitive variables and outputs `sensitive = true`. Don't put secrets in `default =` or tfvars. Tracked tfvars (7 files, e.g. `proxmox/terraform/stacks/maid-cafe-k8s/configuration/prod.tfvars`) hold non-secret config; their comments say tokens come from GitHub Actions.
- Workflows inject `ARM_*`, `proxmox_api_token_id`, and `proxmox_api_token_secret`. Don't add them to tfvars.

### Kubernetes / Argo CD
- `kubernetes/argocd/umapyoi/Manifests/` holds Argo CD `Application` and `AppProject` objects (for example `project-infra.yml`, `frp-client.yaml`). Adding a file there is a deploy, because `iac.yml` syncs the whole directory.
- The `infra` AppProject (`Manifests/project-infra.yml`) allows all sources, destinations, and cluster-scoped kinds (`group: '*'`, `kind: '*'`). Treat any Application that uses it as privileged.
- Kustomize: `kubectl kustomize <dir> >/dev/null`. CI runs `stackrox/kube-linter-action` with `.github/kubelintcfg.yml` on PRs to `main` that touch `kubernetes/**/*.yml|yaml`.
- Gateway listeners: on port 443, an HTTPS listener and a TLS passthrough listener must not share a hostname (Cilium rejects it). Use exact hostnames per public listener. Details: `shared-gateways/README.md`.
- ExternalDNS and Terraform own DNS records. Don't add manual records they already manage.
- Secrets in manifests are SOPS-encrypted or pulled by Vault Secrets Operator. Commit `*.example` templates only (e.g. `ceph-csi-operator/secret.yml.example`).

### Helm
- Charts live under `helm_charts/`. Keep `values.yaml` defaults safe. Run `helm lint` and `helm template` before a PR.

### Ansible
- `raspberrypi/ansible/playbooks/` is the only Ansible tree found. Check the inventory before running anything. Don't run playbooks against production hosts without approval.
- Prefer modules over `shell`/`command`. Use `no_log: true` on tasks that handle credentials.

### nerv (bootc)
- Edit `etc/` and `usr/` only. Prefer drop-in directories (`foo.conf.d/`). Don't write to `/usr/bin` or `/usr/lib` on a node.
- OS packages go in `Containerfile`, per the comments there.
- Secrets live in `crypt/`, encrypted with `crypt/.sops.yaml`: a Vault Transit key (`nerv-sops/keys/main`) plus `age:` recipients, which hold SSH ed25519 public keys. `crypt/refresh.sh` requires `consul-template` and `sops`. Never commit decrypted material.
- `usr/local/bin/sops` and `usr/local/bin/vault` are small POSIX `sh` wrappers, not binaries. Read them before editing.

### Proxmox (maid-cafe-k8s)
- Each guest has its own `<guest-name>.tf`; unnamed guests use `VM <id>.tf` (`VM 104.tf`, `VM 105.tf`, `VM 106.tf`). Keep VMID, node, storage, MAC, firmware, and template flags aligned with the live guest.
- `k8s-01` is `proxmox_virtual_environment_vm.k8s_01` in `symboli-rudolf.tf` (VMID 168, per `outputs.tf`). The README calls its file `k8s-01.tf`; that file does not exist. Grep for `k8s_01` before relying on either name.
- `imports.tf` has a `removed { from = proxmox_vm_qemu.k8s_01 }` block with `destroy = false`. Don't reuse that address.

### FRP gateway (Umapyoi public ingress)
- One Azure VM runs `frps` (FRP `0.72.0`). `frpc` runs in-cluster from `kubernetes/argocd/umapyoi/frp-client`, configured by `frpc.toml` and `settings.env` through Kustomize `configMapGenerator`.
- `frpc.toml`'s `auth.token` is a reference, not a literal. Token and certificate rotation are in `OPERATIONS.md`. Follow it in order.
- Local test: `azure/terraform/stacks/frp-gateway/tests/test-tunnel.sh`. It needs `frps` and `frpc` on `PATH`, `unshare` (user namespaces), `curl`, `ip`, `openssl`, and `python3`.

## 4. Workflows

| Workflow | Trigger | Does |
| --- | --- | --- |
| `azure_terraform_plan.yml` | PR | fmt, validate, plan for Azure stacks |
| `azure_terraform_apply.yml` | Push to `main` for `azure/terraform/stacks/**` except `frp-gateway`; dispatch | Applies via `dflook/terraform-apply@v3`, per stack. Auto-applies on merge. |
| `onprem_cafe_terraform_plan.yml` | PR (paths), dispatch | `Plan safety regression tests` (unittest and node tests), then OpenTofu fmt/validate/plan for `maid-cafe-k8s`. Concurrency `maid-cafe-terraform-prod`, `cancel-in-progress: false` |
| `onprem_cafe_terraform_apply.yml` | `workflow_dispatch` only | Applies Maid Café. Shares the `maid-cafe-terraform-prod` concurrency group |
| `k8s_terraform_plan.yml` | PR (paths for `acm-member-portal`) | Plan |
| `k8s_terraform_apply.yml` | Push to `main` (paths), dispatch | Apply with `TF_WORKSPACE=prod` |
| `umapyoi_public_gateway.yml` | Dispatch: `operation` = `plan` or `deploy` | `plan` uploads the plan to `umapyoi-frp-plans/$GITHUB_SHA/` and writes a summary. `deploy` applies only a `PLAN_ID` of the form `<run>-<attempt>` from a plan on the same commit |
| `kubelint.yml` | PR to `main` touching `kubernetes/**/*.yml|yaml` | kube-linter with `.github/kubelintcfg.yml` |
| `iac-runner-image.yml` | Changes in `images/iac-runner/**` | Builds on PRs; pushes `ghcr.io/acm-uic/iac-runner` only on `main` |
| `labels.yml` | Push to `main` for `.github/labels.yml` | Syncs labels |

Rules for workflow edits:
- Plan and apply are separate jobs. Apply consumes the reviewed plan, not a fresh plan.
- Least-privilege `permissions:`. Keep `id-token: write` only where OIDC is used.
- Pin third-party actions to full SHAs with a version comment, as `azure/login` does. The repo mixes tags and SHAs (`actions/checkout@v4` appears in several). Don't add tag-only pins to new workflows.
- Keep `concurrency` groups on anything that touches production state.
- Use `${{ secrets.* }}` and `${{ vars.* }}`. Never echo them; use `::add-mask::` for derived values.
- The `iac-runner` image installs Terraform 1.9.8, OpenTofu 1.12.6, kube-linter 0.8.3, the Azure CLI, and jq.

## 5. Local setup

`shell.nix` (loaded by `.envrc`, `use nix`) sets:
- `KUBECONFIG="$PWD/k8s-kubeconfig"`. `*-kubeconfig` is gitignored. Never commit it.
- `VAULT_ADDR=https://vault.acmuic.org` and `VAULT_SKIP_VERIFY="true"`. Intentional: the internal Vault uses a self-signed certificate. Don't copy skip-verify into new scripts or new tooling that can verify the CA.
- Packages cover the repo's CI and local work: Ansible, kubectl, Helm, Kustomize, kube-linter, OpenTofu, Azure CLI, bootc, podman, Vault CLI, sops, consul-template, pssh, FRP (`frps`/`frpc`), iproute2, openssl, python3, actionlint, shellcheck, jq, curl, and Node.js.
- Terraform is commented out because nixpkgs' version (1.17.2) does not match the pinned `1.9.8`. Use OpenTofu from the shell, or install Terraform 1.9.8 yourself to match the runner.

Agents may use `shell.nix` through direnv (`direnv exec . <tool>`, or `nix-shell --run '<cmd>'`) to invoke any tool it provides. Check with `command -v` inside that environment, not the host PATH, before concluding a tool is missing. Do not install tools globally or edit `shell.nix` to add one without asking.

## 6. Verification

Run the cheapest check that covers the change. Don't run apply-scale commands to verify a plan-scale change.

| Change | Run |
| --- | --- |
| Terraform (any stack) | `terraform fmt -check -diff -recursive`; in the stack, `terraform init -input=false -backend=false && terraform validate -no-color` (OpenTofu: `tofu`) |
| Maid Café plan tooling (`.github/scripts/`) | `python3 -m unittest discover -s .github/scripts -p 'test_*.py'` and `node --test .github/scripts/test_*proxmox_plan.cjs` |
| Umapyoi gateway script | `shellcheck .github/scripts/umapyoi_gateway_tofu.sh`; the `plan` operation in CI |
| FRP tunnel | `azure/terraform/stacks/frp-gateway/tests/test-tunnel.sh` (isolated namespaces, loopback only) |
| Kustomize / Argo CD manifests | `kubectl kustomize <dir> >/dev/null`; `kube-linter lint --config .github/kubelintcfg.yml <dir>` |
| Helm chart | `helm lint helm_charts/jira` and `helm template helm_charts/jira >/dev/null` |
| Workflows | `actionlint` |
| nerv image | Build only when asked. `make test` / `make latest` only on explicit request |
| Terraform plan review | `plan` only, against the correct workspace and backend; review with the user |

Report every check you ran and its result. A "no changes" plan is evidence only for the stack and state it ran against.

## 7. Git and review

- Every finalized task group MUST be documented in `agent-logs/` with a markdown file. A task group is the set of changes that serves one goal (one feature, one fix, one PR). Log the group, not each request: follow-up requests for the same goal belong to the same entry.
- Prefer reusing an existing entry over creating a file. Before creating one, look in `agent-logs/` for the entry that covers the current task group (same stack and goal). If one exists, append a dated section to it. Create a new file only when no entry covers the group.
- Filename: `<stack>-<YYYY-MM-DD>-<HHMM>-<slug>.md`, where `<stack>` is the directory under the subsystem (e.g. `azure-frp-gateway`, `kubernetes-argocd-umapyoi`, `nerv`), `<HHMM>` is UTC from `date -u` when the entry is first created, and `<slug>` is a short kebab-case summary. Use `repo` for changes that span stacks or touch only root files. Keep the name when appending.
- Each section is headed with its UTC date and time and records the request, files changed, commands run with their results, what was not verified, and any follow-up. Write or update the entry before yielding at the end of the task group. Record outcomes, not intentions. Never include secrets, tokens, or decrypted material.
- Read-only investigations that change nothing are not logged. Anything that edits, creates, or deletes a file, or runs a command against live infrastructure, is logged in its task group's entry.
- Commit `agent-logs/` entries only when the user asks, like all other changes.
- Branch from `main`. Keep branches short-lived.
- Commit subjects follow the repo's style: `type(scope): imperative summary`, with a PR number when merged (e.g. `fix(nerv): ...`, `Publish ... (#NNN)`).
- Don't force-push `main` or rewrite shared history.
- PR descriptions cover: what changed, plan or diff summary, which Argo CD apps or stacks are affected, rollout order, and rollback steps.

## 8. Known gaps and drift (don't fix silently)

- `.gitignore` line 1 is `i# Local .terraform directories`, a stray `i` before the comment. Fix it in its own change.
- `README.md` lists `kubernetes/ansible` and `kubernetes/playbooks`. Neither exists.
- `proxmox/terraform/stacks/maid-cafe-k8s/README.md` references `k8s-01.tf`, which does not exist. See §3.
- Action pins are inconsistent (tags and SHAs).
- Provider pins differ across Azure stacks.

## 9. When to stop and ask

Ask before:
- Running anything in §2 items 2 and 7.
- Changing an Argo CD Application, AppProject, or sync policy in `umapyoi`.
- Changing a `removed` block, `prevent_destroy`, VMID, storage, MAC, or HA policy on a Proxmox guest.
- Editing SOPS files, `.sops.yaml` recipients, or Vault policies.
- Any change outside the working directory's stack (§2 item 11).
- Touching DNS records owned by Terraform (`acm-general`) or ExternalDNS.
- Anything that needs credentials you don't have. Report what's missing; don't guess or fabricate values.
