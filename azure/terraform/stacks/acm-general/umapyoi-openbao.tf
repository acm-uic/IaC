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

# Key Vault reports the source address it sees on the runner's direct HTTPS path.
# The ARM key API used a Microsoft service address outside the firewall rules.
data "http" "umapyoi_openbao_health" {
  url                = "${trimsuffix(azurerm_key_vault.umapyoi_openbao.vault_uri, "/")}/healthstatus"
  request_timeout_ms = 10000

  retry {
    attempts = 2
  }
}

locals {
  openbao_health_headers = {
    for name, value in data.http.umapyoi_openbao_health.response_headers : lower(name) => value
  }
  openbao_runner_ip = try(regex("(?:^|;)\\s*addr=([^;]+)", local.openbao_health_headers["x-ms-keyvault-network-info"])[0], "")

  # Compare network addresses using each firewall rule's prefix length.
  openbao_runner_allowed = anytrue([
    for cidr in azurerm_key_vault.umapyoi_openbao.network_acls[0].ip_rules :
    try(cidrhost("${local.openbao_runner_ip}/${split("/", cidr)[1]}", 0) == cidrhost(cidr, 0), false)
  ])
}

resource "azurerm_role_definition" "umapyoi_openbao_provisioner" {
  name        = "Umapyoi OpenBao Key Provisioner"
  scope       = azurerm_resource_group.acm_general.id
  description = "Create the OpenBao key and read its metadata and rotation policy for Terraform refresh."

  permissions {
    data_actions = [
      "Microsoft.KeyVault/vaults/keys/read",
      "Microsoft.KeyVault/vaults/keys/create/action",
      "Microsoft.KeyVault/vaults/keyrotationpolicies/read",
    ]
  }

  lifecycle {
    precondition {
      condition     = data.http.umapyoi_openbao_health.status_code == 200 && local.openbao_runner_allowed
      error_message = "Key Vault could not confirm an allowed runner IPv4 address. Check /healthstatus and route the runner through an approved network."
    }
  }
}

data "azurerm_client_config" "current" {}

# The key does not exist at bootstrap. Limit the grant to its dedicated vault.
resource "azurerm_role_assignment" "umapyoi_openbao_provisioner" {
  scope              = azurerm_key_vault.umapyoi_openbao.id
  role_definition_id = azurerm_role_definition.umapyoi_openbao_provisioner.role_definition_resource_id
  principal_id       = data.azurerm_client_config.current.object_id
  principal_type     = "ServicePrincipal"

  # A different Terraform caller must not silently take over the CI grant.
  lifecycle {
    prevent_destroy = true
  }
}

# AzureRM 4.9.0 does not retry a forbidden key lookup during RBAC propagation.
resource "time_sleep" "umapyoi_openbao_rbac" {
  create_duration = "10m"
  triggers = {
    assignment = azurerm_role_assignment.umapyoi_openbao_provisioner.id
  }
}

# Rotate in Key Vault and keep old versions enabled for existing data and Raft snapshots.
resource "azurerm_key_vault_key" "umapyoi_openbao_unseal" {
  depends_on = [time_sleep.umapyoi_openbao_rbac]

  name         = "openbao-unseal"
  key_vault_id = azurerm_key_vault.umapyoi_openbao.id
  key_type     = "RSA"
  key_size     = 3072
  key_opts     = ["wrapKey", "unwrapKey"]

  lifecycle {
    prevent_destroy = true
  }
}

resource "azurerm_role_assignment" "umapyoi_openbao_unseal" {
  # The versionless ARM ID covers every version of this key and no other keys.
  scope                = azurerm_key_vault_key.umapyoi_openbao_unseal.resource_versionless_id
  role_definition_name = "Key Vault Crypto Service Encryption User"
  principal_id         = azurerm_user_assigned_identity.umapyoi_openbao.principal_id
  principal_type       = "ServicePrincipal"
}

output "umapyoi_openbao_client_id" {
  description = "Client ID for the openbao service account in the Umapyoi openbao namespace."
  value       = azurerm_user_assigned_identity.umapyoi_openbao.client_id
}
