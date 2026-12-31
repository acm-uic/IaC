resource "harbor_registry" "dockerhub" {
  provider_name = "docker-hub"
  name          = "dockerhub"
  endpoint_url  = "https://hub.docker.com"
  access_id     = var.dockerhub_access_id != "" ? var.dockerhub_access_id : null
  access_secret = var.dockerhub_access_secret != "" ? var.dockerhub_access_secret : null
  description   = "Docker Hub upstream for the dockerhub proxy-cache project."
}

resource "harbor_registry" "ghcr" {
  provider_name = "github"
  name          = "ghcr"
  endpoint_url  = "https://ghcr.io"
  access_id     = var.ghcr_access_id != "" ? var.ghcr_access_id : null
  access_secret = var.ghcr_access_secret != "" ? var.ghcr_access_secret : null
  description   = "GitHub Container Registry upstream for the ghcr proxy-cache project."
}
