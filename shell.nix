with import <nixpkgs> { };

mkShell {
  name = "ACM IaC";
  packages = [
    # Terraform is not in nixpkgs at the pinned version; see images/iac-runner/Dockerfile.
    # terraform # Will compile from source.

    # Configuration management and secrets
    ansible
    sops
    consul-template
    vault-bin

    # Kubernetes
    kubectl
    kubernetes-helm
    kustomize
    kube-linter

    # Infrastructure as Code
    opentofu
    azure-cli

    # Host and image tooling
    bootc
    podman
    pssh

    # FRP gateway tests (tests/test-tunnel.sh) need frps, frpc, ip, openssl, python3
    frp
    iproute2
    openssl
    python3

    # Lint and CI parity (.github/workflows)
    actionlint
    shellcheck
    jq
    curl
    nodejs
  ];

  shellHook = ''
    export KUBECONFIG="$PWD/k8s-kubeconfig";
    export VAULT_ADDR="https://vault.acmuic.org"
    # Intentional: internal Vault uses a self-signed certificate.
    export VAULT_SKIP_VERIFY="true"
  '';
}
