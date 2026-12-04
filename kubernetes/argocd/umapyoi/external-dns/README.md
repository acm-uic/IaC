# Umapyoi ExternalDNS

The Azure `acm-general` stack delegates `umapyoi.acmuic.org` and creates the `umapyoi-externaldns` managed identity. It grants that identity Reader on the resource group for zone discovery and DNS Zone Contributor on the child zone. ExternalDNS uses the TXT owner ID `umapyoi` to track its records. With `policy: sync`, it removes owned records when their Kubernetes sources disappear. Terraform manages the excluded `tunnel` and `k8s-oidc` names.

## Before the first sync

1. Apply the Azure changes from #234. Configure the API server issuer and public JWKS URI as described in the [discovery manifest](../workload-identity/openid-configuration-serve.yaml). cert-manager provisions the public TLS certificate. If the discovery pods started before the API server was configured, restart the deployment to refresh the published documents.
2. Verify the delegation and both public discovery URLs. The issuer hostname is a Terraform-managed CNAME to the public tunnel.

   ```sh
   dig +short NS umapyoi.acmuic.org
   issuer=https://k8s-oidc.umapyoi.acmuic.org
   curl -fsS "$issuer/.well-known/openid-configuration" |
     jq -e --arg issuer "$issuer" '.issuer == $issuer and .jwks_uri == ($issuer + "/openid/v1/jwks")'
   curl -fsS "$issuer/openid/v1/jwks" | jq -e '.keys | length > 0'
   ```

3. Bind the service account to the client ID Azure assigned at creation. Run once per cluster installation with access to the Azure identity and the Umapyoi namespace. Helm references this service account.

   ```sh
   (
     set -eu
     client_id=$(az identity show --subscription 2f98793b-7e2f-4f03-ac5b-7b2ec934dcd7 \
       --resource-group acm-general --name umapyoi-externaldns --query clientId -o tsv)
     test -n "$client_id"
     kubectl --context admin@umapyoi apply -f - <<EOF
   apiVersion: v1
   kind: Namespace
   metadata:
     name: external-dns
   ---
   apiVersion: v1
   kind: ServiceAccount
   metadata:
     name: externaldns
     namespace: external-dns
     annotations:
       azure.workload.identity/client-id: "$client_id"
       azure.workload.identity/tenant-id: "cad5e02f-bae4-42d6-a06e-4377dd3e386f"
   EOF
   )
   ```

Production enables the Azure federated credential through `enable_umapyoi_externaldns_federation` in the `acm-general` variables. The chart runs one ExternalDNS replica. It authenticates with the `externaldns` service account and the public Umapyoi issuer.

After Argo CD syncs the running controller, check `kubectl --context admin@umapyoi -n external-dns logs deployment/external-dns`. For a published application, confirm its record set and the corresponding `externaldns-` TXT record in the child zone. The FRP client’s `frp-ingress-address` CronJob publishes `FRP_GATEWAY` in the public Gateway Service’s load-balancer status. Cilium copies that hostname to the Gateway. ExternalDNS uses it as the CNAME target for accepted HTTPRoutes on the public Gateway. See the [shared Gateway configuration](../shared-gateways/README.md) for the public and LAN attachment labels.
