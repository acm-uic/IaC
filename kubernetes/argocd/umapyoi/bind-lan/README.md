# Umapyoi LAN DNS rollout

AD delegates the internal view of `umapyoi.acmuic.org` to BIND. Azure serves the public view. Application owners declare an exact hostname on an HTTPRoute or TLSRoute and attach it to one intended Gateway. ExternalDNS observes accepted routes and reconciles their DNS records.

| Endpoint | LAN address | Purpose |
| --- | --- | --- |
| `gateway-system/internal` | `172.25.9.31` | LAN-only application traffic |
| `gateway-system/public` | `172.25.9.32` | The same listeners used by the Azure FRP tunnel |
| `ns1.umapyoi.acmuic.org` | `172.25.9.33` | Authoritative primary and RFC 2136 update target |
| `ns2.umapyoi.acmuic.org` | `172.25.9.34` | Authoritative secondary on a different Umapyoi node |

The Argo CD applications track main and auto-sync. Promote the repository changes in the order below. Merging the entire branch starts several controllers concurrently. The AD delegation is a separate operator action.

## 1. Expand the LAN pool

Reserve `172.25.9.31–172.25.9.60` outside DHCP and confirm the new VIPs are free in site IPAM. Merge the pool expansion. Verify that Cilium reports 30 total addresses and the internal Gateway still owns `.31`. Confirm the expected client path to the LAN. The application Services allow `172.25.0.0/16` and `172.29.0.0/16`. VPN traffic arriving with a `172.30.x.x` source needs a separately approved access change.

The shell examples use this context helper.

```sh
k() { kubectl --context admin@umapyoi "$@"; }
k get ciliumloadbalancerippool umapyoi-lan
k -n gateway-system get gateway,svc
```

## 2. Pin public DNS before changing the Gateway

Promote the public target annotation and the FRP publisher change. Wait for both `shared-gateways` and `frp-client` to sync. Verify that Argo CD's public CNAME still points to the tunnel, that the public OIDC discovery document and JWKS are available, and that the CronJob only writes `kube-system/cilium-ingress`. The Terraform-owned public issuer CNAME and tunnel A/AAAA aliases stay in Azure.

```sh
dig @1.1.1.1 +short argocd.umapyoi.acmuic.org CNAME
dig @1.1.1.1 +short tunnel.umapyoi.acmuic.org A
dig @1.1.1.1 +short tunnel.umapyoi.acmuic.org AAAA
```

## 3. Move the public Gateway Service to Cilium L2

Use a maintenance window for the `.32` commit. Cilium 1.20 preserves an existing Service's load-balancer class during reconciliation. Kubernetes requires Service replacement to move from the FRP class to `io.cilium/l2-announcer`. FRP reaches the generated Service by name, so current connections can drop while Cilium recreates it.

First verify that the **live Gateway spec** requests `cilium-lan` and `.32` and that the Service is owned by `Gateway/public`. If the generated Service still has the old FRP class, delete **only** that generated Service. Watch Cilium recreate it under the same name.

```sh
k -n gateway-system get gateway public -o jsonpath='{.spec.gatewayClassName}{" "}{.spec.addresses}{"\n"}'
k -n gateway-system get svc cilium-gateway-public -o jsonpath='{.metadata.ownerReferences}{" "}{.spec.loadBalancerClass}{"\n"}'
# During the approved window, after checking the owner, desired spec and old class:
k -n gateway-system delete svc cilium-gateway-public
k -n gateway-system get gateway,svc -w
```

Wait for the public Gateway to be Programmed with `.32`, its existing routes to be Accepted, and both Service ports to answer. From an allowed LAN host, preserve the hostname and TLS SNI while bypassing DNS. Check the Argo CD UI and the CLI's native gRPC connection. From off-network repeat the application and OIDC checks through public DNS. Confirm frpc is connected.

```sh
curl -fsS --resolve argocd.umapyoi.acmuic.org:443:172.25.9.32 https://argocd.umapyoi.acmuic.org/ -o /dev/null
curl -fsS --resolve k8s-oidc.umapyoi.acmuic.org:443:172.25.9.32 https://k8s-oidc.umapyoi.acmuic.org/.well-known/openid-configuration
```

## 4. Bootstrap BIND and verify the primary and secondary

Create the namespace and keys before promoting the BIND application. Use a trusted workstation with `tsig-keygen` from the BIND utilities. The commands create missing Secrets and retain existing keys on retries. Back up both keys in the site's secret store. The update key allows authenticated updates and zone listing. The transfer key lets ns2 receive notifications and transfers. Only ns1 and private ExternalDNS receive the update credential.

```sh
(
  set -eu
  umask 077
  keydir=$(mktemp -d)
  trap 'rm -f "$keydir/update.key" "$keydir/value" "$keydir/transfer.key"; rmdir "$keydir"' EXIT
  if [ -z "$(k get namespace umapyoi-dns --ignore-not-found -o name)" ]; then
    k create namespace umapyoi-dns
  fi
  if [ -z "$(k -n umapyoi-dns get secret bind-update --ignore-not-found -o name)" ]; then
    tsig-keygen -a hmac-sha256 umapyoi-lan-update > "$keydir/update.key"
    awk -F'"' '/^[[:space:]]*secret / {printf "%s", $2}' "$keydir/update.key" > "$keydir/value"
    test -s "$keydir/value"
    k -n umapyoi-dns create secret generic bind-update \
      --from-file=update.key="$keydir/update.key" --from-file=value="$keydir/value"
  fi
  if [ -z "$(k -n umapyoi-dns get secret bind-transfer --ignore-not-found -o name)" ]; then
    tsig-keygen -a hmac-sha256 umapyoi-transfer > "$keydir/transfer.key"
    k -n umapyoi-dns create secret generic bind-transfer --from-file=transfer.key="$keydir/transfer.key"
  fi
)
```

Promote the BIND application. Verify the two `ceph-rbd` claims are Bound, the pods are Ready on distinct nodes, and the two Services advertise their expected VIPs. Both instances depend on the cluster and its storage. A persistent secondary can serve its last transferred zone during a primary outage up to the SOA expiry of seven days.

```sh
k -n umapyoi-dns get pods -o wide
k -n umapyoi-dns get pvc,svc
for ns in 172.25.9.33 172.25.9.34; do
  dig @"$ns" +norecurse umapyoi.acmuic.org SOA
  dig @"$ns" +tcp +norecurse umapyoi.acmuic.org NS
  dig @"$ns" +short tunnel.umapyoi.acmuic.org A
  dig @"$ns" +short tunnel.umapyoi.acmuic.org AAAA
done
```

Check for the authoritative-answer flag, equal SOA serials, and tunnel addresses matching public DNS. The primary copies the seed only onto an empty volume. Subsequent starts use the dynamic zone and its journal.

## 5. Enable LAN route publication

Promote `external-dns-lan`. Its RFC 2136 provider connects to ns1's in-cluster Service and uses signed AXFR to list records. It watches HTTPRoutes and TLSRoutes with matching parents in `gateway-system`. The LAN controller's annotation prefix isolates it from Azure's tunnel target override. The private controller publishes Gateway IPv4 addresses and tracks its own TXT records with owner ID `umapyoi-lan`.

Verify `argocd` and `k8s-oidc` both return `.32` on **both** BIND servers. The expected ownership record for Argo CD is `externaldns-a-argocd.umapyoi.acmuic.org`. Public Argo CD and OIDC should still resolve through the tunnel. The private publisher deliberately includes the OIDC route and excludes the infrastructure names `tunnel`, `ns1`, and `ns2`.

Use a disposable application with an HTTPRoute on the internal Gateway's `https` listener in a namespace labeled `umapyoi.acmuic.org/lan-routes=true`. Check that its exact hostname resolves to `.31` on both BIND servers, serves the intended backend, and has no public answer. Remove the test route and verify both its private address and ownership TXT disappear. Use one intended parent Gateway per hostname, since multiple accepted parents can produce multiple targets.

## 6. Delegate in AD

From each AD DNS server, verify UDP **and** TCP 53 reach both BIND VIPs. In DNS Manager on a writable DC, open the internal `acmuic.org` forward lookup zone and choose **New Delegation** for the child `umapyoi`. Enter both nameservers and their IPv4 addresses from the table above. This creates the two NS referrals and the in-bailiwick glue. BIND already serves matching NS and A records. The public Azure parent delegation is independent. [Windows DNS zone delegation](https://learn.microsoft.com/en-us/windows-server/networking/dns/manage-dns-zones#delegate-a-zone)

Verify the referral and application answers through both `addc1.acmuic.org` and `addc2.acmuic.org` after replication. Repeat through router resolvers `172.29.0.1`, `172.29.0.5`, and `10.100.100.1` from a network that can reach them. A router with its own parent override needs a child rule forwarding this suffix to AD or BIND. Check an ordinary LAN client's HTTPS connection and an off-network client's public answer. Previously cached AD negative answers may last up to one hour.

Cluster CoreDNS currently forwards this suffix to public resolvers. Preserve that path through cutover and verify FRP still resolves `tunnel` publicly, Entra can read the public issuer and keys, and cert-manager's public DNS-01 self-checks still succeed.

## Recovery and maintenance

- **DNS publication.** Revert the private ExternalDNS application commit to stop writes. BIND continues serving its data. Restore from the primary PVC and journal or the most recent consistent backup. The claims are retained on Argo CD prune and application deletion. After restoring ns1, verify its serial is newer than the secondary's or retransfer ns2 from the restored primary.
- **AD cutover.** Remove the internal child delegation and glue to restore the previous AD behavior, which returned NXDOMAIN. Keep both BIND addresses serving through cached referral TTLs. If internal clients need public apps during recovery, an interim child delegation to the actual Azure nameservers reaches those apps through FRP. Record the original decision before changing AD.
- **Gateway cutover.** Restore the prior `public` Gateway spec with class `cilium-frp`, then recreate its generated Service if it still has the L2 class. The Azure target annotation can continue serving public route DNS through FRP. Verify OIDC and Argo CD off-network. Drain cached private answers or restore a working LAN path before releasing `.32`.
- **Tunnel address replacement.** The seed contains Azure's static public IPv4 and IPv6 addresses. If either is replaced, update the seed in Git for future restores and update the running primary with a signed `nsupdate` transaction using the operator's copy of the update key. Replace the `tunnel` A/AAAA RRsets with the values from the Azure gateway outputs. Check both authoritative servers against the public answers. Editing the seed alone does not change an existing dynamic zone.
- **Key changes.** Keep the update key file and raw Secret value in sync. Coordinate key rotation across the clients and BIND instances, then verify signed updates, zone transfers, and SOA agreement. A projected Secret change by itself does not reload a running BIND process or an environment variable.
