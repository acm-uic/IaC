# Umapyoi shared Gateways

Both Gateways terminate HTTPS with the same cert-manager certificate for `*.umapyoi.acmuic.org`. Use a single DNS label under that zone. Choose the Gateway in the HTTPRoute’s `parentRefs`.

| Gateway in `gateway-system` | Namespace opt-in label | Address | DNS |
| --- | --- | --- | --- |
| `public` | `umapyoi.acmuic.org/public-routes=true` | `tunnel.umapyoi.acmuic.org` via FRP | ExternalDNS publishes the accepted route’s hostname and tracks it with a TXT record. |
| `internal` | `umapyoi.acmuic.org/lan-routes=true` | `172.25.9.31` via Cilium L2 announcements | Point the hostname at this address in the LAN resolver. Public ExternalDNS ignores the internal Gateway. |

The internal Service accepts traffic from `172.25.0.0/16` and `172.29.0.0/16`. Its Cilium IP pool reserves a single address beyond DHCP, and the Service has no NodePorts.

Label the application's namespace for the chosen Gateway. For example, an application with a Service named `web` on port 80 can use this public route.

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: web
  namespace: example
spec:
  parentRefs:
    - name: public
      namespace: gateway-system
      sectionName: https
  hostnames:
    - web.umapyoi.acmuic.org
  rules:
    - backendRefs:
        - name: web
          port: 80
```

For LAN access, use `name: internal` and the LAN namespace label. The `https` listener serves port 443. Attach an HTTPRoute to `sectionName: http` to serve port 80 or to configure a redirect.

The Azure `acm-general` stack grants the cert-manager identity permission to read, write, and delete TXT record sets in `umapyoi.acmuic.org`. During DNS-01 validation, cert-manager creates the TXT record set for the requested name and deletes it after removing the last challenge value. The shared Gateway wildcard uses `_acme-challenge.umapyoi.acmuic.org`, and the Argo CD certificate uses `_acme-challenge.argocd.umapyoi.acmuic.org`. The wildcard TLS Secret stays in `gateway-system`. The public Gateway also has exact-host listeners for Kubernetes OIDC discovery, using its existing certificate in `workload-identity-system`.
