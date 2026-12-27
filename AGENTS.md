# AGENTS.md

Guidance for AI agents working in this repository. The human overview is `README.md`. If this guide conflicts with a subsystem runbook, report the discrepancy first. Follow the more specific runbook without bypassing approval requirements. Don't expand the task to fix unrelated documentation.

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
| `raspberrypi/ansible/playbooks/`, `vsphere/ansible/playbooks/` | Raspberry Pi and vSphere automation | Ansible |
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
2. **Review plans before applying.** Not every workflow applies the plan reviewed on the PR (see §4). Don't run `apply`, `destroy`, `import`, `state rm`, `state mv`, `force-unlock`, or select the `prod` workspace against real backends from a local machine unless the user asks for that exact command.
3. **Never hand-edit or download remote state.** Azure backends use `acmhybridstore` / `acm-terraform-state`. Don't download, restore, or overwrite `*.tfstate` files. Use `removed`/`import` blocks or a reviewed `state mv`.
4. **Never commit secrets.** No plaintext keys, tokens, kubeconfigs, passwords, or decrypted SOPS content. Secrets come from GitHub Actions secrets/vars, Vault (`vault.acmuic.org`), SOPS, or Vault Secrets Operator. Scan diffs before proposing a commit.
5. **Don't print secret values.** Use a format-aware parser to list only key names (e.g. `jq -r 'keys[]'` for a JSON object, a safe YAML loader for YAML mappings). Never dump the input, parser errors containing source lines, or values. Don't rely on regex redaction.
6. **Don't disable safety checks to get green.** No `-target`, `checkov:skip`, removing `prevent_destroy`, flipping `removed { destroy = false }`, changing `cancel-in-progress`, or renaming status checks to unblock a change without a stated reason in the PR.
7. **Ask before production-impacting commands.** This includes dispatching either gateway operation (`plan` or `deploy`), publishing NERV images (`make`, `make latest`, `make test`), `bootc upgrade && reboot`, production `kubectl apply`, `kubectl delete` or `helm upgrade`, DNS changes, and changes to Proxmox guests (VMIDs, storage, HA) or `kube-system` / `gateway-system` resources. In `nerv/`, **bare `make` defaults to `latest` and reboots cluster nodes**.
8. **Keep the status check name `Plan safety regression tests` stable.** The Maid Café plan workflow notes that branch protection depends on it.
9. **Don't commit or push unless the user asks.**
10. **Don't edit other people's SOPS/tfvars/secret files** (`enc.yml`, `.sops.yaml`, `configuration/*.tfvars`) without asking.
11. **Stay in your stack.** Your scope is the directory you started in (e.g. `nerv/` or `kubernetes/argocd/umapyoi/`). The only exception without approval is reading repository files for context. Before creating, editing, deleting, or running tools against another stack, stop and ask. Name the files, the proposed change or command, and why this task needs it. Proceed only with explicit approval for that specific action. For example, permission to edit `nerv/` does not cover editing or validating Kubernetes manifests.

## 3. Conventions by subsystem

### Terraform / OpenTofu
- Each stack is a root module. Read its `backend` block and runbook before selecting a backend, state key or variable file. Most use `azurerm` and `configuration/<env>.tfvars`; `1_k8s_cluster_setup` uses the `kubernetes` backend and `configurations/acmapp_prod.tfvars`. State keys need not match stack names (e.g. `umapyoi-frp-gateway.tfstate`).
- Respect `required_version` and provider pins. `acm-general`, `sysadmin-demo` and `acm-member-portal` require Terraform `1.9.8`; `vault-injector` requires exactly `1.5.2`. Don't upgrade pins incidentally.
- The Maid Café and `acm-member-portal` workflows set `TF_WORKSPACE: prod`.
- Renaming a resource label needs a `moved` block or `state mv`. Renaming a file alone changes nothing (`maid-cafe-k8s/README.md`).
- `lifecycle.prevent_destroy` and `removed { destroy = false }` are deliberate. Read the comment before changing them.
- Mark sensitive variables and outputs `sensitive = true`. Don't put secrets in `default =` or tfvars. Tracked tfvars (7 files, e.g. `proxmox/terraform/stacks/maid-cafe-k8s/configuration/prod.tfvars`) hold non-secret config; their comments say tokens come from GitHub Actions.
- Workflows inject `ARM_*`, `proxmox_api_token_id`, and `proxmox_api_token_secret`. Don't add them to tfvars.

### Kubernetes / Argo CD
- `kubernetes/argocd/umapyoi/Manifests/` holds Argo CD `Application` and `AppProject` objects (for example `project-infra.yml`, `frp-client.yaml`). Adding a file there is a deploy, because `iac.yml` syncs the whole directory.
- The `infra` AppProject (`Manifests/project-infra.yml`) allows all sources, destinations, and cluster-scoped kinds (`group: '*'`, `kind: '*'`). Treat any Application that uses it as privileged.
- `umapyoi/Manifests/` contains plain YAML, not a Kustomize root. Check the source, destination, project and sync policy of each affected Application. See §6 for checks by manifest type.
- Gateway listeners: on port 443, an HTTPS listener and a TLS passthrough listener must not share a hostname (Cilium rejects it). Use exact hostnames per public listener. Details: `shared-gateways/README.md`.
- ExternalDNS and Terraform own DNS records. Don't add manual records they already manage.
- Secrets in manifests are SOPS-encrypted or pulled by Vault Secrets Operator. Commit `*.example` templates only (e.g. `ceph-csi-operator/secret.yml.example`).

### Helm
- Charts live under `helm_charts/`. Keep `values.yaml` defaults safe. Run `helm lint` and `helm template` before a PR.

### Ansible
- Check the inventory and target hosts for both Raspberry Pi and vSphere automation. Don't run playbooks against production hosts without approval.
- Prefer modules over `shell`/`command`. Use `no_log: true` on tasks that handle credentials.

### nerv (bootc)
- Put configuration and scripts in `etc/` or `usr/`. Prefer drop-ins (`foo.conf.d/`). Don't write to `/usr/bin` or `/usr/lib` on a node.
- Put OS package changes near the end of `Containerfile`, before the `etc/` and `usr/` copies. Follow the comments there.
- `make test` builds and pushes `:test` without rebooting nodes. To activate it, separately obtain approval for `bootc upgrade && reboot` on `bootc-test` only. `make latest` (also bare `make`) publishes the production image and triggers cluster upgrades and reboots.
- Secrets live in `crypt/`, encrypted with `crypt/.sops.yaml`: a Vault Transit key (`nerv-sops/keys/main`) plus `age:` recipients, which hold SSH ed25519 public keys. `crypt/refresh.sh` requires `consul-template` and `sops`. Never commit decrypted material.
- `usr/local/bin/sops` and `usr/local/bin/vault` are small POSIX `sh` wrappers, not binaries. Read them before editing.

### Proxmox (maid-cafe-k8s)
- Each guest has its own `<guest-name>.tf`; unnamed guests use `VM <id>.tf` (`VM 104.tf`, `VM 105.tf`, `VM 106.tf`). Keep VMID, node, storage, MAC, firmware, and template flags aligned with the live guest.
- `k8s-01` is `proxmox_virtual_environment_vm.k8s_01` in `symboli-rudolf.tf` (VMID 168, per `outputs.tf`). The README calls its file `k8s-01.tf`; that file does not exist. Grep for `k8s_01` before relying on either name.
- `imports.tf` has a `removed { from = proxmox_vm_qemu.k8s_01 }` block with `destroy = false`. Don't reuse that address.

### FRP gateway (Umapyoi public ingress)
- One Azure VM runs `frps` (FRP `0.72.0`). `frpc` runs in-cluster from `kubernetes/argocd/umapyoi/frp-client`, configured by `frpc.toml` and `settings.env` through Kustomize `configMapGenerator`.
- `frpc.toml`'s `auth.token` is a reference, not a literal. Token and certificate rotation are in `OPERATIONS.md`. Follow it in order.
- The tunnel test requires Linux with unprivileged user namespaces, `unshare`, `curl`, `ip`, `openssl` and `python3`. Both `frps --version` and `frpc --version` must report exactly `0.72.0`. If the shell supplies another version, use matching binaries on `PATH`; don't relax the test.
- For saved-plan review, follow the gateway `README.md` at the planned commit. Match the runner's OpenTofu version (`1.12.6`), not whatever is on `PATH`. Use `tofu init -backend=false -lockfile=readonly` and `tofu show -no-color` on the saved plan in a private temporary directory. Remove it after review. Don't publish the plan or its contents.

## 4. Workflows

| Workflow | Trigger | Does |
| --- | --- | --- |
| `azure_terraform_plan.yml` | PR touching this workflow or Azure stacks except `frp-gateway` | Checks formatting, validates and plans only `acm-general` and `sysadmin-demo` |
| `azure_terraform_apply.yml` | Push to `main` touching this workflow or Azure stacks except `frp-gateway`; no dispatch | Auto-applies only `acm-general` and `sysadmin-demo` via `dflook/terraform-apply@v3` |
| `onprem_cafe_terraform_plan.yml` | PR (paths), dispatch | `Plan safety regression tests` and `maid-cafe-k8s` OpenTofu fmt/validate/plan run independently. Concurrency `maid-cafe-terraform-prod`, `cancel-in-progress: false` |
| `onprem_cafe_terraform_apply.yml` | Dispatch only; shares the plan concurrency group | Review a fresh production plan first. Dispatch generates and applies its **own** saved plan, not the PR plan |
| `k8s_terraform_plan.yml` | PR (paths for `acm-member-portal`) | Plan |
| `k8s_terraform_apply.yml` | Push to `main` (paths), dispatch | `acm-member-portal` runs `terraform apply -auto-approve` in `prod` without a saved plan |
| `umapyoi_public_gateway.yml` | Same-repo PR to `main` (paths) | Backend-free OpenTofu validation and Kustomize rendering of `frp-client` only. No production plan |
| `umapyoi_public_gateway.yml` | Dispatch on `main` (approval required for each operation) | `plan` can create the `prod` workspace and uploads a private plan to Azure. `deploy` applies the reviewed plan ID (`<run>-<attempt>`) for the same commit |
| `kubelint.yml` | PR to `main` touching `kubernetes/**/*.yml` or `kubernetes/**/*.yaml` | kube-linter with `.github/kubelintcfg.yml` |
| `iac-runner-image.yml` | Changes in `images/iac-runner/**` | Builds on PRs; pushes `ghcr.io/acm-uic/iac-runner` only on `main` |
| `labels.yml` | Push to `main` for `.github/labels.yml` | Syncs labels |

Rules for workflow edits:
- For new workflows, separate plan and apply jobs and apply the exact reviewed plan. Don't assume existing workflows provide this guarantee; see the table above.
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
- The shell imports unpinned `<nixpkgs>`. Check tool versions, not just availability, especially FRP and OpenTofu (§3). Terraform is not included. Use the version required by the stack; don't substitute OpenTofu for a Terraform pin.

Agents may use `shell.nix` through direnv (`direnv exec . <tool>`, or `nix-shell --run '<cmd>'`) to invoke any tool it provides. Check with `command -v` inside that environment, not the host PATH, before concluding a tool is missing. Do not install tools globally or edit `shell.nix` to add one without asking.

## 6. Verification

Run the cheapest check that covers the change. Don't run apply-scale commands to verify a plan-scale change.

| Change | Run |
| --- | --- |
| Terraform / OpenTofu | In the stack: `terraform fmt -check -diff -recursive`, then `terraform init -input=false -backend=false && terraform validate -no-color`. Use `tofu` for OpenTofu stacks; add `-lockfile=readonly` to gateway init |
| Maid Café plan tooling (`.github/scripts/`) | `python3 -m unittest discover -s .github/scripts -p 'test_*.py'` and `node --test .github/scripts/test_*proxmox_plan.cjs` |
| Umapyoi gateway script | `shellcheck .github/scripts/umapyoi_gateway_tofu.sh` and the PR validation checks in §4. Don't dispatch `plan` or `deploy` as a verification step |
| FRP tunnel | `azure/terraform/stacks/frp-gateway/tests/test-tunnel.sh` (isolated namespaces, loopback only) |
| Kubernetes YAML, including plain Argo CD manifests | `kube-linter lint --config .github/kubelintcfg.yml <dir>` from the repo root. Review Argo CD settings per §3 |
| Kustomize roots only | Also run `kubectl kustomize <dir> >/dev/null` where a kustomization file exists |
| Helm chart | `helm lint helm_charts/jira` and `helm template helm_charts/jira >/dev/null` |
| Workflows | `actionlint` |
| NERV image | No build by default. Get explicit approval before any publish or reboot (§2–3) |
| Terraform / OpenTofu plan review | Verify the commit, workspace and backend with the user. Review the saved plan when available (§3 for FRP). Don't apply during review |

Report every check you ran and its result. A "no changes" plan is evidence only for the stack and state it ran against.

## 7. Git and review

- Branch from `main`. Keep branches short-lived.
- Commit subjects follow the repo's style: `type(scope): imperative summary`, with a PR number when merged (e.g. `fix(nerv): ...`, `Publish ... (#NNN)`).
- Commit messages should state the goal the change advances and explain why this approach helps achieve it. Use the body when the subject alone doesn't convey both.
- Keep durable decisions in architecture docs and operational procedures in runbooks. Keep session notes and agent transcripts out of version control.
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
- Any cross-stack action beyond reading repository files for context (§2 item 11).
- Touching DNS records owned by Terraform (`acm-general`) or ExternalDNS.
- Anything that needs credentials you don't have. Report what's missing; don't guess or fabricate values.
