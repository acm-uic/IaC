# Harbor has no API for trusted CAs. Core trusts a CA only after the
# certificate is present in the container trust store, typically by mounting
# this file at /etc/harbor/ssl/ad-ca/ca.crt so Harbor's install_cert step
# loads it. Keep ldap_verify_cert enabled; verification fails until that
# mount is in place.
#
# certs/ad-ca.crt is the mount source for the ROSE Harbor container. It must
# stay identical to the Dex ConfigMap named below.

check "ad_ca_matches_argocd" {
  assert {
    condition     = join("\n", [for line in split("\n", local.ad_ca_pem) : trimspace(line)]) == join("\n", [for line in split("\n", local.ad_ca_vendored) : trimspace(line)])
    error_message = "certs/ad-ca.crt must match data.ad.crt in kubernetes/argocd/umapyoi/argocd/ad-ca.yaml."
  }
}
