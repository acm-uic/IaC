locals {
  # Same AD CA Dex mounts from kubernetes/argocd/umapyoi/argocd/ad-ca.yaml.
  ad_ca_configmap = yamldecode(file("${path.module}/../../../../kubernetes/argocd/umapyoi/argocd/ad-ca.yaml"))
  ad_ca_pem       = trimspace(local.ad_ca_configmap.data["ad.crt"])
  ad_ca_vendored  = trimspace(file("${path.module}/certs/ad-ca.crt"))

  ldap_url            = "ldaps://activedirectory.acmuic.org:636"
  ldap_base_dn        = "OU=ACMUsers,DC=acmuic,DC=org"
  ldap_group_base_dn  = "OU=ACMGroups,DC=acmuic,DC=org"
  ldap_admin_group_dn = "CN=ACMLANAdmins,OU=ACMGroups,DC=acmuic,DC=org"
}
