# OpenBao on Umapyoi

Argo CD deploys three Raft servers in the `openbao` namespace. Each needs a distinct
node and a 10 GiB `ceph-rbd` claim. Two unsealed voters form a quorum.

## LAN web UI

Open <https://bao.umapyoi.acmuic.org> from the LAN. Argo CD labels the
`openbao` namespace with `umapyoi.acmuic.org/lan-routes=true`. The
[HTTPRoute](routes.yaml) attaches only to the `https` listener of
`gateway-system/internal`. LAN ExternalDNS publishes the hostname in BIND at
`172.25.9.31`. The route covers the UI and the `/v1/` API it uses. OpenBao
still requires authentication.

The Gateway serves the existing wildcard certificate to browsers. Its
`BackendTLSPolicy` verifies `openbao-active.openbao.svc` on port 8200 against
the [public OpenBao CA certificate](gateway-ca.yaml). The Service follows
the active Raft node. Server certificate renewals need no Git changes.
When rotating the CA, add the new public root alongside the old one in
`ca.crt` before switching issuers. Remove the old root only after all three
servers present certificates signed by the new CA.

After sync, check for `Accepted=True` and `ResolvedRefs=True` on the route
and policy. Both LAN resolvers should return `172.25.9.31`, the public lookup
should return no address, and the HTTPS request should reach `/ui/`.

```sh
kubectl --context admin@umapyoi -n openbao describe httproute/openbao backendtlspolicy/openbao-active
host=bao.umapyoi.acmuic.org
dig @172.25.9.33 +short "$host" A
dig @172.25.9.34 +short "$host" A
dig @1.1.1.1 +short "$host" A
curl -fsSL -o /dev/null -w '%{http_code} %{url_effective}\n' "https://$host/"
```

To check isolation independently of DNS, run the following from the LAN.
The public Gateway should reject the TLS handshake or return a routing
error. It must never serve the OpenBao UI.

```sh
curl --resolve "$host:443:172.25.9.32" -sS -o /dev/null -w '%{http_code}\n' "https://$host/ui/"
```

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

## Internal TLS

The Application picks up `tls.yaml` alongside the chart. cert-manager creates a
private CA in `openbao` and issues one 90-day server certificate shared by the
three pods. Only the server Secret is mounted. The server certificate covers
loopback, the Services and the three Raft pod names. Add the new pod names and
verify issuance before increasing the replica count.

Once Argo CD has created the resources, verify the certificate and local HTTPS
connection before initializing. Wait for `openbao-0` to be running first.

```sh
kubectl --context admin@umapyoi -n openbao wait --for=condition=Ready \
  certificate/openbao-server --timeout=180s
kubectl --context admin@umapyoi -n openbao exec openbao-0 -- bao status
```

A sealed server returns exit code 2 with a status report. The pods stay unready
until unsealed. Resolve any TLS error before proceeding.

For other workloads, use `https://openbao.openbao.svc:8200`. Distribute only the
public CA certificate (`tls.crt` from `openbao-ca`) in a separate trust bundle.
Point `BAO_CACERT` or the injected agent's CA setting at that file. Never copy
either private key into client namespaces.

Restrict access to the CA Secret and permission to request certificates or
create pods in this namespace. Monitor both certificates. cert-manager renews
the server certificate 15 days before expiry and OpenBao reloads the mounted
files. Plan CA rotation separately, distributing both roots before switching
issuers and reissuing the server certificate. See the
[cert-manager CA guidance](https://cert-manager.io/docs/configuration/ca/).

## First initialization

Use this procedure only with empty volumes. For existing Shamir-sealed Raft data,
take a snapshot and follow [seal migration](https://openbao.org/docs/concepts/seal/#seal-migration).
Standalone data requires a storage migration.

1. Check that all three claims are bound and all servers are running. From
   `openbao-0`, confirm `bao status` shows the Azure Key Vault seal and
   `Initialized` is false. Stop if the seal type is Shamir.
2. In a private terminal, run `bao operator init -recovery-shares=5 -recovery-threshold=3`
   inside **only `openbao-0`**. Distribute the recovery shares to separate custodians
   and secure the initial root token outside the cluster. Keep both out of logs and Git.
3. Wait for `openbao-0` to unseal and become active. Inside `openbao-1` and then
   `openbao-2`, run the following command. Wait for each to unseal automatically
   with the same Key Vault key before continuing.

   ```sh
   bao operator raft join -leader-ca-cert=@/openbao/tls/ca.crt \
     https://openbao-0.openbao-internal.openbao.svc:8200
   ```

   `BAO_CACERT` verifies the local API connection. The join flag passes the CA
   certificate to the server so it can verify the leader.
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
