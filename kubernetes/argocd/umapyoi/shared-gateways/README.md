# Umapyoi shared Gateways

See the [LAN DNS rollout](../bind-lan/README.md) for the Gateway Service cutover, BIND deployment, and AD delegation.

| Gateway in `gateway-system` | Address | HTTPS routing |
| --- | --- | --- |
| `public` | `tunnel.umapyoi.acmuic.org` via FRP or `172.25.9.32` from the LAN | Register an exact hostname on port 443 and attach a route to that listener. Both addresses reach the same listeners and backends. |
| `internal` | `172.25.9.31` via Cilium L2 announcements | Label the application namespace `umapyoi.acmuic.org/lan-routes=true` and attach an HTTPRoute to `https`. LAN ExternalDNS publishes its hostname in BIND. |

## Public HTTPS

Choose TLS termination for each public hostname. The SNI hostname in the client's TLS handshake selects the listener before any HTTP request arrives. On port 443, Cilium rejects an HTTPS listener and a TLS passthrough listener when their hostnames overlap. Use an exact hostname for each public listener on this port.

- **Gateway termination** uses an `HTTPS` listener in `Terminate` mode and an `HTTPRoute`. The Gateway can reuse `umapyoi-wildcard-tls` for any single-label name under `umapyoi.acmuic.org`. OIDC discovery uses this mode with its own certificate on `oidc-https`.
- **Pod termination** uses a `TLS` listener in `Passthrough` mode and a `TLSRoute` to the backend's TLS port. The pod serves its own certificate. Argo CD uses `argocd-tls` and the `argocd-server` Service on port 443 for both the web UI and native gRPC.

For example, to terminate TLS for `web.umapyoi.acmuic.org` at the public Gateway, add this listener under `spec.listeners` in `public.yaml`. It reserves the hostname for the `web` namespace.

```yaml
- name: web-https
  hostname: web.umapyoi.acmuic.org
  port: 443
  protocol: HTTPS
  tls:
    mode: Terminate
    certificateRefs:
      - name: umapyoi-wildcard-tls
  allowedRoutes:
    namespaces:
      from: Selector
      selector:
        matchLabels:
          kubernetes.io/metadata.name: web
    kinds:
      - kind: HTTPRoute
```

Attach the application's HTTPRoute to the named listener.

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: web
  namespace: web
spec:
  parentRefs:
    - name: public
      namespace: gateway-system
      sectionName: web-https
  hostnames:
    - web.umapyoi.acmuic.org
  rules:
    - backendRefs:
        - name: web
          port: 80
```

The shared HTTP listener on port 80 accepts HTTPRoutes from namespaces labeled `umapyoi.acmuic.org/public-routes=true`. Use `sectionName: http` for plain HTTP or an HTTPS redirect.

## LAN access and certificates

The internal Gateway accepts traffic from `172.25.0.0/16` and `172.29.0.0/16`. The Cilium LAN pool spans `172.25.9.31` through `172.25.9.60`. The Gateway requests `172.25.9.31`, and its Service has no NodePorts. Public ExternalDNS ignores this Gateway. Its wildcard HTTPS listener serves single-label names using `umapyoi-wildcard-tls`. To use the example HTTPRoute on the LAN, change its parent to `internal` and its section name to `https`.

The Azure `acm-general` stack grants the cert-manager identity permission to read, write, and delete TXT record sets in `umapyoi.acmuic.org`. During DNS-01 validation, cert-manager creates the TXT record set and removes it after the last challenge value is gone. The wildcard certificate uses `_acme-challenge.umapyoi.acmuic.org`. Its TLS Secret stays in `gateway-system`. Argo CD uses `_acme-challenge.argocd.umapyoi.acmuic.org` and stores its TLS Secret in `argocd`. Each DNS-01 ClusterIssuer is restricted to the namespace that owns its certificate.
