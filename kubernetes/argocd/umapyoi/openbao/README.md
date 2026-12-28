# OpenBao on Umapyoi

Argo CD deploys three Raft servers in the `openbao` namespace. Each needs a distinct
node and a 10 GiB `ceph-rbd` claim. Two unsealed voters form a quorum.

## Before the first sync

1. Provision the `acm-general` Azure resources first. The `umapyoi-openbao`
   identity needs Key Vault Crypto Service Encryption User on the
   `openbao-unseal` key in `acmuic-umapyoi-openbao`. Allow time for the role
   assignment and federated credential to propagate.
2. Verify [Umapyoi OIDC discovery](../external-dns/README.md#before-the-first-sync)
   and the Azure Workload Identity webhook. Keep the FRP tunnel, gateway,
   issuer certificate and discovery service able to start while OpenBao is sealed.
   New pods download the digest-pinned Azure KMS plugin from GHCR into a pod-local
   volume. Servers also need HTTPS access to Microsoft Entra ID and Key Vault.
3. Create the namespace and server service account before merging the Application.
   The Azure-assigned client ID is the `umapyoi_openbao_client_id` Terraform output.
   The following reads it directly from the managed identity. Restrict who can
   run pods as this account or request tokens for it.

   ```sh
   (
     set -eu
     identity=$(az identity show --subscription 2f98793b-7e2f-4f03-ac5b-7b2ec934dcd7 \
       --resource-group acm-general --name umapyoi-openbao -o json)
     client_id=$(printf '%s' "$identity" | jq -er '.clientId | select(length > 0)')
     tenant_id=$(printf '%s' "$identity" | jq -er '.tenantId | select(length > 0)')
     kubectl --context admin@umapyoi apply -f - <<EOF_SA
   apiVersion: v1
   kind: Namespace
   metadata:
     name: openbao
   ---
   apiVersion: v1
   kind: ServiceAccount
   metadata:
     name: openbao
     namespace: openbao
     annotations:
       azure.workload.identity/client-id: "$client_id"
       azure.workload.identity/tenant-id: "$tenant_id"
   EOF_SA
   )
   ```

## First initialization

Use this procedure only with empty volumes. For existing Shamir-sealed Raft data,
take a snapshot and follow [seal migration](https://openbao.org/docs/concepts/seal/#seal-migration).
Standalone data requires a storage migration. The chart uses HTTP for the in-cluster
API. Configure TLS before sending production secrets over the network.

1. Check that all three claims are bound and all servers are running. From
   `openbao-0`, confirm `bao status` shows the Azure Key Vault seal and
   `Initialized` is false. Stop if the seal type is Shamir.
2. In a private terminal, run `bao operator init -recovery-shares=5 -recovery-threshold=3`
   inside **only `openbao-0`**. Distribute the recovery shares to separate custodians
   and secure the initial root token outside the cluster. Keep both out of logs and Git.
3. Wait for `openbao-0` to unseal and become active. Inside `openbao-1` and then
   `openbao-2`, run `bao operator raft join http://openbao-0.openbao-internal:8200`.
   Each joining server uses the same Key Vault key to unseal automatically.
4. Verify all pods are Ready. From an authenticated session, check that
   `bao operator raft list-peers` shows one leader and two followers, all voters.

## Restarts and recovery

Restart one server at a time. With its original claim, each server unseals
automatically. Confirm `bao status` reports `Sealed` as false and the server is a
healthy voter before restarting another. If it stays sealed, check the plugin
download, token projection, OIDC endpoints, Azure role assignment and key status.

**Recovery shares cannot replace the Key Vault key.** Keep the vault and all key
versions needed by live data and retained snapshots available. Migrate the seal
before retiring the key. Reverting the configuration alone cannot restore Shamir
unsealing. See [OpenBao auto-unseal and recovery](https://openbao.org/docs/concepts/seal/#auto-unseal).
