resource "harbor_config_auth" "ad" {
  auth_mode         = "ldap_auth"
  primary_auth_mode = true

  ldap_url             = local.ldap_url
  ldap_search_dn       = var.ldap_search_dn
  ldap_search_password = var.ldap_search_password
  ldap_base_dn         = local.ldap_base_dn
  ldap_uid             = "sAMAccountName"
  ldap_filter          = "(objectClass=person)"
  ldap_scope           = "2"
  ldap_verify_cert     = true

  ldap_group_base_dn    = local.ldap_group_base_dn
  ldap_group_filter     = "(objectClass=group)"
  ldap_group_gid        = "cn"
  ldap_group_membership = "memberof"
  ldap_group_scope      = "2"
  ldap_group_admin_dn   = local.ldap_admin_group_dn
}
