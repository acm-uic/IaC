resource "azurerm_user_assigned_identity" "umapyoi_gateway_acme" {
  name                = "umapyoi-gateway-acme"
  resource_group_name = azurerm_resource_group.acm_general.name
  location            = azurerm_resource_group.acm_general.location
  tags                = local.umapyoi_tags
}

resource "azurerm_federated_identity_credential" "umapyoi_gateway_acme" {
  name                = "umapyoi-cert-manager"
  resource_group_name = azurerm_resource_group.acm_general.name
  parent_id           = azurerm_user_assigned_identity.umapyoi_gateway_acme.id
  audience            = ["api://AzureADTokenExchange"]
  issuer              = "https://${azurerm_dns_cname_record.umapyoi_oidc.name}.${azurerm_dns_zone.umapyoi.name}"
  subject             = "system:serviceaccount:cert-manager:cert-manager"
}

resource "azurerm_role_definition" "umapyoi_gateway_acme" {
  name        = "Umapyoi ACME TXT Record Manager"
  scope       = azurerm_resource_group.acm_general.id
  description = "Manage Azure DNS TXT record sets for cert-manager DNS-01 challenges."

  permissions {
    actions = [
      "Microsoft.Network/dnsZones/TXT/read",
      "Microsoft.Network/dnsZones/TXT/write",
      "Microsoft.Network/dnsZones/TXT/delete",
    ]
  }
}

resource "azurerm_role_assignment" "umapyoi_gateway_acme" {
  scope              = azurerm_dns_zone.umapyoi.id
  role_definition_id = azurerm_role_definition.umapyoi_gateway_acme.role_definition_resource_id
  principal_id       = azurerm_user_assigned_identity.umapyoi_gateway_acme.principal_id
  principal_type     = "ServicePrincipal"

  lifecycle {
    create_before_destroy = true
  }
}
