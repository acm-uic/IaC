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

# Keep the record set and its Azure role scope in place between ACME orders.
# cert-manager adds a challenge value, then removes just that value after validation.
resource "azurerm_dns_txt_record" "umapyoi_gateway_acme" {
  name                = "_acme-challenge"
  zone_name           = azurerm_dns_zone.umapyoi.name
  resource_group_name = azurerm_resource_group.acm_general.name
  ttl                 = 60
  tags                = local.umapyoi_tags

  record {
    value = "reserved-for-umapyoi-gateway-acme"
  }

  lifecycle {
    ignore_changes = [record]
  }
}

resource "azurerm_role_assignment" "umapyoi_gateway_acme" {
  scope                = azurerm_dns_txt_record.umapyoi_gateway_acme.id
  role_definition_name = "DNS Zone Contributor"
  principal_id         = azurerm_user_assigned_identity.umapyoi_gateway_acme.principal_id
  principal_type       = "ServicePrincipal"
}

# ArgoCD acme record 
resource "azurerm_dns_txt_record" "umapyoi_gateway_acme" {
  name                = "_acme-challenge.argocd"
  zone_name           = azurerm_dns_zone.umapyoi.name
  resource_group_name = azurerm_resource_group.acm_general.name
  ttl                 = 60
  tags                = local.umapyoi_tags

  record {
    value = "reserved-for-umapyoi-argocd-acme"
  }

  lifecycle {
    ignore_changes = [record]
  }
}

resource "azurerm_role_assignment" "umapyoi_gateway_acme" {
  scope                = azurerm_dns_txt_record.umapyoi_argocd_acme.id
  role_definition_name = "DNS Zone Contributor"
  principal_id         = azurerm_user_assigned_identity.umapyoi_gateway_acme.principal_id
  principal_type       = "ServicePrincipal"
}
