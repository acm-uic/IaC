# Umapyoi internal service TLS

`umapyoi-internal-ca` is a cert-manager CA ClusterIssuer backed by a dedicated
intermediate. Its root key stays offline. The only initial server identity is
`echo.pki-canary.svc.cluster.local` in `pki-canary`. The separate `pki-client`
namespace can consume trust. Neither a workload nor a leaf is deployed by Argo CD.

Merging registers three **manual-sync** Applications in the privileged `infra`
project. They have no automatic prune, self-heal or cascading deletion finalizer.
Review the exact Git revision and rendered diff before each sync. The parent
`iac` app still reconciles their definitions automatically. Restrict sync and
override access. Monitor drift, especially missing policies or bindings.

| Application | What it manages |
| --- | --- |
| [internal-pki-policy](../Manifests/internal-pki-policy.yaml) | Three [validating admission policies](https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/) and their Deny bindings |
| [trust-manager](../Manifests/trust-manager.yaml) | Jetstack chart v0.26.0, Bundle CRD, webhook, controller and [scoped RBAC](trust-manager-values.yaml) |
| [internal-pki](../Manifests/internal-pki.yaml) | [Bundle](resources/bundle.yaml) and [ClusterIssuer](resources/issuer.yaml) only |

## Issuance boundary

cert-manager v1.21.3 [automatically approves internal issuer requests](https://cert-manager.io/docs/usage/certificaterequest/#approval).
Admission runs before an object can reach that controller. Leave the default
approver running. Adding a competing approver alone would allow a race.

- [Certificates](policy/certificates.yaml) reserve the issuer name on create and
  update. Each allowed namespace must match its own exact DNS SAN. No wildcard,
  extra identity, alternative subject, CA, signing usage or client authentication
  is allowed. Leaves last at most 30 days and require key rotation.
- [CertificateRequests](policy/requests.yaml) carry opaque CSRs. Only the
  authenticated `system:serviceaccount:cert-manager:cert-manager` controller
  may submit them for this issuer in the allowed namespace, with a Certificate
  owner and constrained leaf profile. The controller generates the CSR from the
  admitted Certificate. A copied owner or claimed username grants no access.
  Request specs are immutable. Status updates for approval and issuance continue.
- [Kubernetes CSRs](policy/kubernetes-csrs.yaml) for this signer are denied,
  including approval through the separate Kubernetes API.
- The Argo CD and Gateway DNS-01 ClusterIssuers, workload identity's namespaced
  HTTP-01 Issuer, trust-manager's webhook Issuer and [OpenBao's private
  issuers](../openbao/README.md) use other names. They retain their existing
  approval paths. Keep OpenBao's root, keys and clients separate.

Treat each issuing namespace as one administrative boundary. Anyone able to
create Certificates there can request its permitted identity. Restrict that
permission and access to leaf Secrets and pod creation. Reserve control of
namespace creation, reuse and labels, admission and bindings, ClusterIssuers,
Bundles, RBAC, Argo CD, and the `cert-manager`, `trust-manager` and
`umapyoi-trust` namespaces for trusted administrators. Forbid tenant controller
impersonation, token minting, approval/status writes and alternate issuers
referencing the signing Secret. Protect target ConfigMaps from untrusted writers.

## Bootstrap in order

Run these steps only in an approved change window. Examples assume this
directory and `k() { kubectl --context admin@umapyoi "$@"; }`. Stop at any
failed check. Keep the signing Secret absent through steps 1–4.

1. Verify Kubernetes 1.30+ with the v1 admission policy API and plugin enabled
   on **every** API server, cert-manager and its webhooks healthy, cluster
   resource namespace `cert-manager`, controller identity as above and cluster
   DNS suffix `cluster.local`. Check there is no conflicting trust-manager
   release, Bundle, issuer, signer Secret or existing use of the reserved names.
   Check RBAC, encryption at rest, encrypted backups and restore access. Record
   Ready, revision, expiry and renewal time for the existing Certificates.

   ```sh
   k get certificates -A
   k get clusterissuers
   k -n cert-manager get secret umapyoi-internal-signer-v1 --ignore-not-found -o name
   k get certificates,certificaterequests -A -o json | jq -r '
     .items[] | select(.spec.issuerRef.name=="umapyoi-internal-ca") |
     [.kind,.metadata.namespace,.metadata.name] | @tsv'
   k get csr -o json | jq -r '
     .items[] | select(.spec.signerName=="clusterissuers.cert-manager.io/umapyoi-internal-ca") |
     .metadata.name'
   ```

2. Prepare dedicated namespaces `trust-manager`, `umapyoi-trust`, `pki-canary`
   and `pki-client` after checking ownership. Sync **internal-pki-policy**.
   Verify all three bindings enforce Deny, the policies have observed their
   current generation and type checking has no warnings. Run the dry runs as
   an operator with create access, without impersonating cert-manager. Verify
   enforcement through each API server before proceeding. Repeat the inventory
   above. **Admission is not retroactive.** Investigate and remove any pre-policy
   objects for the reserved signer, including pending or approved requests,
   with approval. Recheck after any lapse in enforcement.

   ```sh
   k get validatingadmissionpolicies -o custom-columns=NAME:.metadata.name,GEN:.metadata.generation,SEEN:.status.observedGeneration,WARNINGS:.status.typeChecking.expressionWarnings
   k get validatingadmissionpolicybindings
   python3 tests/admission.py --context admin@umapyoi
   ```

   The test needs Python 3, PyYAML, OpenSSL and kubectl. It sends only server
   dry runs. It checks the canary and all three existing public Certificate
   specs and exercises denials including a forged direct request and a native
   CSR. A permissions error or an unrelated webhook rejection fails the test.

3. Sync **trust-manager**. Verify the CRD is Established, the webhook
   Certificate is Ready and the Deployment is Available. The chart may read
   Secrets in `umapyoi-trust`, so keep that namespace free of secrets and
   workloads. Confirm the trust-manager service account cannot read Secrets
   in `cert-manager` or write ConfigMaps in `default`, where it only records
   Bundle events. All of these checks must return `no`.

   ```sh
   k auth can-i --as=system:serviceaccount:trust-manager:trust-manager get secret/umapyoi-internal-signer-v1 -n cert-manager
   k auth can-i --as=system:serviceaccount:trust-manager:trust-manager list secrets -n cert-manager
   k auth can-i --as=system:serviceaccount:trust-manager:trust-manager watch secrets -n cert-manager
   k auth can-i --as=system:serviceaccount:trust-manager:trust-manager patch configmaps -n default
   ```

   Use the site's offline PKI ceremony to create a
   dedicated root and a path-length-zero intermediate with critical CA basic
   constraints and certificate-signing key usage. Back up both securely.
   Independently authenticate the self-signed public root fingerprint and
   verify the chain, key match and validity on a protected workstation.
   Allow more than a full leaf lifetime plus the recovery window on both CAs.

4. Publish **only** the verified public root PEM. Never source trust from a
   signing Secret, intermediate, leaf `ca.crt` or a system CA package.
   Opt in both pilot namespaces and selectively sync only the **Bundle** in
   **internal-pki**. Check Synced and compare the complete root set at both
   targets to the approved source. The fingerprint command below checks the
   first PEM certificate only, so use it only for single-root bootstrap.
   No other namespace should have the target.
   Removing the opt-in label removes the managed ConfigMap.

   ```sh
   k -n umapyoi-trust create configmap umapyoi-internal-roots --from-file=roots.pem=root.pem
   k label namespace pki-canary pki-client umapyoi.acmuic.org/internal-trust=true
   # After selectively syncing the Bundle
   k wait --for=condition=Synced bundle/umapyoi-internal-trust --timeout=120s
   k get configmap -A --field-selector metadata.name=umapyoi-internal-trust
   for ns in pki-canary pki-client; do
     k -n "$ns" get configmap umapyoi-internal-trust -o jsonpath='{.data.roots\.pem}' |
       openssl x509 -noout -fingerprint -sha256
   done
   ```

5. Repeat the admission checks and inventory. Provision the intermediate from
   protected files outside the checkout, with shell tracing off. `chain.pem`
   contains the intermediate followed by its public root. Never import the
   root key. The create command fails on a name collision. Sync the
   **ClusterIssuer** in **internal-pki** and test issuance.

   ```sh
   k -n cert-manager create secret tls umapyoi-internal-signer-v1 --cert=chain.pem --key=intermediate.key
   # After syncing the ClusterIssuer
   k wait --for=condition=Ready clusterissuer/umapyoi-internal-ca --timeout=120s
   k create -f tests/canary.yaml
   k -n pki-canary wait --for=condition=Ready certificate/echo --timeout=120s
   k -n pki-canary get certificaterequests
   k -n pki-canary get certificate echo -o jsonpath='{.status.revision}{" "}{.status.renewalTime}{"\n"}'
   # Expect denial by internal-ca-certificates.umapyoi.acmuic.org
   k -n pki-canary patch certificate echo --type=merge --dry-run=server \
     -p '{"spec":{"dnsNames":["other.pki-canary.svc.cluster.local"]}}'
   ```

   Expect an Approved, Ready request from the cert-manager service account.
   A server dry-run patch changing the SAN to another service must be denied.
   Verify a forced canary renewal as below. Recheck public and OpenBao Ready
   conditions and monitor their next scheduled renewals. Avoid forcing ACME
   orders during validation. Remove the test Certificate and its leftover
   `echo-tls` Secret after testing if no canary runs.

## Server and client usage

Use [the canary Certificate](tests/canary.yaml) as the server example. Mount
only `echo-tls` on the server and serve the full `tls.crt` chain with `tls.key`.
For an HTTPS test, provide an approved echo Service with that FQDN on port 443.
Mount the public ConfigMap on the client and scope trust to this internal
connection. Keep hostname verification on. Neither mount should use `subPath`.

```yaml
# Pod spec excerpt
volumes:
  - name: internal-trust
    configMap:
      name: umapyoi-internal-trust
containers:
  - name: client
    # ... existing client image and settings ...
    volumeMounts:
      - name: internal-trust
        mountPath: /etc/umapyoi
        readOnly: true
```

```sh
curl --fail --cacert /etc/umapyoi/roots.pem https://echo.pki-canary.svc.cluster.local/
```

Check a wrong hostname and unrelated trust root both fail. Reload applications
that cache files after any update. To onboard a service, review its namespace
and exact service FQDN together in the Certificate policy, update the controller
namespace check and add positive and cross-namespace negative tests. To onboard
a client, add it to both chart target namespaces and the Bundle selector, sync
those changes and opt in the namespace. The trust label grants no issuance.
Remove permissions and clean up outstanding objects before reusing a namespace.

## Renewal, rotation and recovery

- Monitor Certificate Ready, expiry, renewal time and revision, CA expiries,
  Bundle Synced, target fingerprints and webhook health. The example renews
  ten days before expiry. After `cmctl renew --context admin@umapyoi -n pki-canary echo`,
  wait for a higher revision and Ready. Check the served key changed, the chain
  verifies, the SAN matches and the server reloaded its mounted files.
- The [CA issuer](https://cert-manager.io/docs/configuration/ca/) does not
  rotate its signer, cap leaves at CA expiry or automatically reissue them
  on Secret replacement. For a new root, first update the protected source
  ConfigMap with **old and new public roots**. Verify both fingerprints in
  each mounted [trust bundle](https://cert-manager.io/docs/trust/trust-manager/)
  and reload clients. For an intermediate-only rotation retain the current root.
  Provision a new versioned signer Secret, change `resources/issuer.yaml`
  in review, sync, renew the canary and verify the new chain. Renew every
  affected leaf in batches. Retain the old trust until all old leaves have
  expired, clients have reloaded and rollback is closed. Then retire the old
  root and signer, verify the old chain fails and check every target again.
- On distribution failure inspect Bundle conditions, events, source, selectors,
  RBAC and webhook health. Restore the verified public root set and reload
  clients before switching signers. On key loss restore the known-good signer
  from encrypted backup under operator approval or rotate. After restoring a
  cluster, keep the signer offline until admission and queued requests have
  been checked again.
- On suspected compromise or policy failure, stop signing immediately by
  removing the ClusterIssuer and isolating the signer under incident approval.
  Keep admission active. Audit requests, issued identities and access. For a
  compromised signing key, replace the trust chain, withdraw compromised trust
  promptly and reissue leaves. Routine overlap can extend attacker access.
- For planned rollback, switch clients and servers back first. If both chains
  remain trusted and uncompromised, restore the previous signer reference and
  reissue as needed. For teardown remove leaves and requests, then the issuer
  and signer, then the Bundle and targets. Remove the chart only if unused.
  Verify no signer or outstanding requests remain before removing policies
  and bindings last. Explicitly remove managed resources under approval before
  reverting Application definitions. A Git revert alone can orphan them.
