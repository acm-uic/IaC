variable "harbor_url" {
  description = "HTTPS URL of the Harbor instance on the ROSE Data Server."
  type        = string
  default     = "https://harbor.acmuic.org"
}

variable "harbor_username" {
  description = "Harbor administrator used by the provider. The admin account stays on database authentication after LDAP is enabled."
  type        = string
  default     = "admin"
}

variable "harbor_password" {
  description = "Password for harbor_username. Supply it from the environment or a secret store; do not put it in tfvars."
  type        = string
  sensitive   = true
}

variable "harbor_insecure" {
  description = "Skip TLS verification when talking to Harbor. Keep false once harbor.acmuic.org has a publicly trusted certificate."
  type        = bool
  default     = false
}

variable "ldap_search_dn" {
  description = "Bind DN Harbor uses to search Active Directory. Same directory Dex uses; the DN itself is not stored in this repository."
  type        = string
}

variable "ldap_search_password" {
  description = "Password for ldap_search_dn. Supply it from the environment or a secret store; do not put it in tfvars."
  type        = string
  sensitive   = true
}

variable "dockerhub_access_id" {
  description = "Optional Docker Hub username for the proxy-cache registry endpoint. Leave empty for anonymous pulls."
  type        = string
  default     = ""
}

variable "dockerhub_access_secret" {
  description = "Optional Docker Hub password or token. Required when dockerhub_access_id is set."
  type        = string
  sensitive   = true
  default     = ""
}

variable "ghcr_access_id" {
  description = "Optional GitHub username for the GHCR proxy-cache registry endpoint. Leave empty for anonymous pulls of public images."
  type        = string
  default     = ""
}

variable "ghcr_access_secret" {
  description = "Optional GitHub token for GHCR. Required when ghcr_access_id is set."
  type        = string
  sensitive   = true
  default     = ""
}
