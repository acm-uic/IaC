output "harbor_url" {
  description = "Harbor URL this stack configures."
  value       = var.harbor_url
}

output "ad_ca_certificate" {
  description = "AD CA PEM that Harbor core must trust before LDAPS verification succeeds. Mount certs/ad-ca.crt into the Harbor container."
  value       = local.ad_ca_vendored
}

output "ad_ca_mount_path" {
  description = "Path inside the Harbor container where install_cert loads an extra CA named ca.crt."
  value       = "/etc/harbor/ssl/ad-ca/ca.crt"
}

output "library_ci_robot_name" {
  description = "Full name of the library CI robot account."
  value       = harbor_robot_account.library_ci.full_name
}

output "library_ci_robot_secret" {
  description = "Secret for the library CI robot. Harbor generates it; the value is stored in state."
  value       = harbor_robot_account.library_ci.secret
  sensitive   = true
}

output "cluster_pull_robot_name" {
  description = "Full name of the cluster pull robot account."
  value       = harbor_robot_account.cluster_pull.full_name
}

output "cluster_pull_robot_secret" {
  description = "Secret for the cluster pull robot. Harbor generates it; the value is stored in state."
  value       = harbor_robot_account.cluster_pull.secret
  sensitive   = true
}
