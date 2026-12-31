resource "harbor_config_system" "main" {
  project_creation_restriction = "adminonly"
  robot_name_prefix            = "robot$"
  robot_token_expiration       = 30
}

resource "harbor_interrogation_services" "main" {
  vulnerability_scan_policy = "Daily"
  default_scanner           = "Trivy"
}

resource "harbor_garbage_collection" "main" {
  schedule        = "Daily"
  delete_untagged = true
  delete_tag      = true
  workers         = 1
}
