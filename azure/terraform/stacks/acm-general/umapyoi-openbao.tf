resource "azurerm_user_assigned_identity" "umapyoi_openbao" {
  name                = "umapyoi-openbao"
  resource_group_name = azurerm_resource_group.acm_general.name
  location            = azurerm_resource_group.acm_general.location
  tags                = local.umapyoi_tags
}

resource "azurerm_federated_identity_credential" "umapyoi_openbao" {
  name                = "umapyoi-openbao"
  resource_group_name = azurerm_user_assigned_identity.umapyoi_openbao.resource_group_name
  parent_id           = azurerm_user_assigned_identity.umapyoi_openbao.id
  audience            = ["api://AzureADTokenExchange"]
  issuer              = "https://${azurerm_dns_cname_record.umapyoi_oidc.name}.${azurerm_dns_zone.umapyoi.name}"
  subject             = "system:serviceaccount:openbao:openbao"
}

resource "azurerm_key_vault" "umapyoi_openbao" {
  name                       = "acmuic-umapyoi-openbao"
  resource_group_name        = azurerm_resource_group.acm_general.name
  location                   = azurerm_resource_group.acm_general.location
  tenant_id                  = data.azurerm_subscription.current.tenant_id
  sku_name                   = "standard"
  enable_rbac_authorization  = true
  soft_delete_retention_days = 90
  purge_protection_enabled   = true
  tags                       = local.umapyoi_tags

  # OpenBao needs the public endpoint from on-premises, including during recovery.
  public_network_access_enabled = true

  network_acls {
    default_action = "Deny"
    bypass         = "None"
    ip_rules = [
      "131.193.0.0/16",
      "128.248.0.0/16",
      "192.43.252.0/24",
    ]
  }

  lifecycle {
    prevent_destroy = true

    precondition {
      condition     = data.azurerm_subscription.current.tenant_id == data.azuread_client_config.current.tenant_id
      error_message = "The tenant_id output used for OpenBao workload identity must match the vault subscription's tenant."
    }
  }
}

# ARM creates the first version without granting CI any Key Vault data-plane access.
# Rotate in Key Vault and keep old versions enabled for existing data and Raft snapshots.
resource "azapi_resource" "umapyoi_openbao_unseal" {
  type      = "Microsoft.KeyVault/vaults/keys@2024-11-01"
  parent_id = azurerm_key_vault.umapyoi_openbao.id
  name      = "openbao-unseal"

  body = {
    properties = {
      kty     = "RSA"
      keySize = 3072
      keyOps  = ["wrapKey", "unwrapKey"]
      attributes = {
        enabled = true
      }
    }
  }

  # ARM cannot update an existing key. Treat changes as replacements so
  # prevent_destroy blocks them at plan time.
  replace_triggers_refs = ["properties"]

  lifecycle {
    prevent_destroy = true
  }
}

resource "azurerm_role_assignment" "umapyoi_openbao_unseal" {
  # The versionless ARM ID covers every version of this key and no other keys.
  scope                = azapi_resource.umapyoi_openbao_unseal.id
  role_definition_name = "Key Vault Crypto Service Encryption User"
  principal_id         = azurerm_user_assigned_identity.umapyoi_openbao.principal_id
  principal_type       = "ServicePrincipal"
}

output "umapyoi_openbao_client_id" {
  description = "Client ID for the openbao service account in the Umapyoi openbao namespace."
  value       = azurerm_user_assigned_identity.umapyoi_openbao.client_id
}
