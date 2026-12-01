data "azurerm_dns_zone" "acmuic_app" {
  name                = "acmuic.app"
  resource_group_name = azurerm_resource_group.acm_general.name
}

data "azurerm_dns_zone" "acmuic_org" {
  name                = "acmuic.org"
  resource_group_name = azurerm_resource_group.acm_general.name
}

resource "azurerm_dns_cname_record" "flourishconf_acmuic_org" {
  name                = "flourishconf"
  zone_name           = data.azurerm_dns_zone.acmuic_org.name
  resource_group_name = azurerm_resource_group.acm_general.name
  ttl                 = 300
  record              = "docker1.acmuic.org"
}

output "azurerm_dns_zone_acm_uic" {
  value = data.azurerm_dns_zone.acmuic_org
}

resource "azurerm_dns_cname_record" "doom_acmuic_org" {
  name                = "doom"
  zone_name           = data.azurerm_dns_zone.acmuic_org.name
  resource_group_name = azurerm_resource_group.acm_general.name
  ttl                 = 300
  record              = "acm.cs.uic.edu"
}

resource "azurerm_dns_cname_record" "playground_acmuic_org" {
  name                = "playground"
  zone_name           = data.azurerm_dns_zone.acmuic_org.name
  resource_group_name = azurerm_resource_group.acm_general.name
  ttl                 = 300
  record              = "acm.cs.uic.edu"
}

resource "azurerm_dns_cname_record" "status_acmuic_org" {
  name                = "status"
  zone_name           = data.azurerm_dns_zone.acmuic_org.name
  resource_group_name = azurerm_resource_group.acm_general.name
  ttl                 = 300
  record              = "acm-uic.github.io"
}

resource "azurerm_dns_zone" "umapyoi" {
  name                = "umapyoi.${data.azurerm_dns_zone.acmuic_org.name}"
  resource_group_name = azurerm_resource_group.acm_general.name
  tags                = { SIG = "SIGSysAdmin" }
}

resource "azurerm_dns_ns_record" "umapyoi" {
  name                = "umapyoi"
  zone_name           = data.azurerm_dns_zone.acmuic_org.name
  resource_group_name = data.azurerm_dns_zone.acmuic_org.resource_group_name
  ttl                 = 300
  records             = azurerm_dns_zone.umapyoi.name_servers
  tags                = { SIG = "SIGSysAdmin" }
}

# The gateway stack owns these Standard public IPs. Azure DNS aliases follow them.
data "azurerm_public_ip" "umapyoi_gateway" {
  for_each            = toset(["ipv4", "ipv6"])
  name                = "umapyoi-frp-${each.key}"
  resource_group_name = "umapyoi-frp-rg"
}

resource "azurerm_dns_a_record" "umapyoi_tunnel" {
  name                = "tunnel"
  zone_name           = azurerm_dns_zone.umapyoi.name
  resource_group_name = azurerm_dns_zone.umapyoi.resource_group_name
  ttl                 = 300
  target_resource_id  = data.azurerm_public_ip.umapyoi_gateway["ipv4"].id
  tags                = { SIG = "SIGSysAdmin" }
}

resource "azurerm_dns_aaaa_record" "umapyoi_tunnel" {
  name                = azurerm_dns_a_record.umapyoi_tunnel.name
  zone_name           = azurerm_dns_zone.umapyoi.name
  resource_group_name = azurerm_dns_zone.umapyoi.resource_group_name
  ttl                 = 300
  target_resource_id  = data.azurerm_public_ip.umapyoi_gateway["ipv6"].id
  tags                = { SIG = "SIGSysAdmin" }
}

# Entra must resolve the issuer before ExternalDNS can authenticate.
resource "azurerm_dns_cname_record" "umapyoi_oidc" {
  name                = "k8s-oidc"
  zone_name           = azurerm_dns_zone.umapyoi.name
  resource_group_name = azurerm_dns_zone.umapyoi.resource_group_name
  ttl                 = 300
  record              = "${azurerm_dns_a_record.umapyoi_tunnel.name}.${azurerm_dns_zone.umapyoi.name}"
  tags                = { SIG = "SIGSysAdmin" }
}
