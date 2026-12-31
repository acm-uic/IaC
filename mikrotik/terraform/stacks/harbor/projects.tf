resource "harbor_project" "library" {
  name                   = "library"
  public                 = false
  vulnerability_scanning = true
  force_destroy          = false
}

resource "harbor_project" "dockerhub" {
  name                           = "dockerhub"
  public                         = false
  vulnerability_scanning         = true
  registry_id                    = harbor_registry.dockerhub.registry_id
  proxy_cache_local_on_not_found = true
  force_destroy                  = false
}

resource "harbor_project" "ghcr" {
  name                           = "ghcr"
  public                         = false
  vulnerability_scanning         = true
  registry_id                    = harbor_registry.ghcr.registry_id
  proxy_cache_local_on_not_found = true
  force_destroy                  = false
}

resource "harbor_project_member_group" "library_users" {
  project_id    = harbor_project.library.id
  role          = "developer"
  type          = "ldap"
  ldap_group_dn = "CN=ACMUsers,OU=ACMGroups,DC=acmuic,DC=org"
}

resource "harbor_project_member_group" "dockerhub_users" {
  project_id    = harbor_project.dockerhub.id
  role          = "guest"
  type          = "ldap"
  ldap_group_dn = "CN=ACMUsers,OU=ACMGroups,DC=acmuic,DC=org"
}

resource "harbor_project_member_group" "ghcr_users" {
  project_id    = harbor_project.ghcr.id
  role          = "guest"
  type          = "ldap"
  ldap_group_dn = "CN=ACMUsers,OU=ACMGroups,DC=acmuic,DC=org"
}
