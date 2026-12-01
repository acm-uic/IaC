locals {
  umapyoi_tags = {
    owner   = "clee231@acmuic.org"
    project = "umapyoi"
    SIG     = "SIGSysAdmin"
  }
}

resource "azurerm_user_assigned_identity" "umapyoi_externaldns" {
  name                = "umapyoi-externaldns"
  resource_group_name = azurerm_resource_group.acm_general.name
  location            = azurerm_resource_group.acm_general.location
  tags                = local.umapyoi_tags
}

variable "enable_umapyoi_externaldns_federation" {
  description = "Enable token exchange after the Umapyoi service-account signing key rotation."
  type        = bool
  default     = false
}

resource "azurerm_federated_identity_credential" "umapyoi_externaldns" {
  count = var.enable_umapyoi_externaldns_federation ? 1 : 0

  name                = "umapyoi-externaldns"
  resource_group_name = azurerm_user_assigned_identity.umapyoi_externaldns.resource_group_name
  parent_id           = azurerm_user_assigned_identity.umapyoi_externaldns.id
  audience            = ["api://AzureADTokenExchange"]
  issuer              = "https://${azurerm_dns_cname_record.umapyoi_oidc.name}.${azurerm_dns_zone.umapyoi.name}"
  subject             = "system:serviceaccount:external-dns:externaldns"
}

# The Azure provider lists zones by resource group before applying its domain filter.
resource "azurerm_role_assignment" "umapyoi_externaldns_reader" {
  scope                = azurerm_resource_group.acm_general.id
  role_definition_name = "Reader"
  principal_id         = azurerm_user_assigned_identity.umapyoi_externaldns.principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "umapyoi_externaldns_contributor" {
  scope                = azurerm_dns_zone.umapyoi.id
  role_definition_name = "DNS Zone Contributor"
  principal_id         = azurerm_user_assigned_identity.umapyoi_externaldns.principal_id
  principal_type       = "ServicePrincipal"
}

output "umapyoi_externaldns_client_id" {
  description = "Client ID for the Umapyoi externaldns service account."
  value       = azurerm_user_assigned_identity.umapyoi_externaldns.client_id
}
