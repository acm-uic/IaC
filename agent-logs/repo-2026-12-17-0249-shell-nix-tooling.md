# repo: expand shell.nix tooling and document Vault skip-verify

- Time: 2026-12-17 02:49 UTC (from `date -u`)
- Stack: repo (root files only)

## Request

Add to `shell.nix` the tooling the repo needs. Keep `VAULT_SKIP_VERIFY="true"`, which is intentional because the internal Vault uses a self-signed certificate. Document in AGENTS.md that agents may use the shell via direnv.

## Files changed

- `shell.nix`: added `kubernetes-helm`, `kustomize`, `kube-linter`, `opentofu`, `azure-cli`, `frp`, `iproute2`, `openssl`, `python3`, `actionlint`, `shellcheck`, `jq`, `curl`, `nodejs`. Kept the existing packages. Terraform stays commented out, because nixpkgs ships 1.17.2 and the repo pins 1.9.8. Added comments on `VAULT_SKIP_VERIFY` and the package groups. Behaviour of the existing shellHook variables is unchanged.
- `AGENTS.md` §5 and §6 were updated to match, and the direnv note was added. That work is covered by the AGENTS.md commit, not this entry.

## Commands run

- `nix-shell --run 'for t in ...; do command -v $t; done'` with the 23 listed tools: all resolved. Versions reported: frps/frpc 0.72.0, tofu 1.13.11, kube-linter 0.8.3, helm v4.3.2, sops 3.13.3.
- `direnv allow .` then `direnv exec . sh -c 'command -v tofu; command -v frps; echo $VAULT_SKIP_VERIFY'`: tofu and frps resolved from the Nix store; `VAULT_SKIP_VERIFY=true`.
- Secret scan of `shell.nix` (private-key headers, `password =`, `token =`, 64-hex): no matches.
- `git diff -- shell.nix` reviewed by eye before committing.

## Not verified

- Terraform 1.9.8 was not installed in the shell; its absence is documented.
- No Nix evaluation of the file other than the `nix-shell` run above.
- The `frp` package was confirmed by running the binaries, not by reading its derivation.

## Follow-up

- Terraform is not provided by the shell. Install 1.9.8 separately if needed, or track the nixpkgs version.
