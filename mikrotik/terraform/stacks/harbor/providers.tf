terraform {
  required_version = ">= 1.9.0"

  required_providers {
    harbor = {
      source  = "goharbor/harbor"
      version = "3.13.0"
    }
  }
}

provider "harbor" {
  url      = var.harbor_url
  username = var.harbor_username
  password = var.harbor_password
  insecure = var.harbor_insecure
}
