output "handoff" {
  description = "Bastion gcloud 스크립트용 비민감 계약. 시크릿 값은 포함하지 않습니다."
  value = {
    schema_version         = 1
    project_id             = var.project_id
    region                 = var.region
    cluster_name           = var.cluster_name
    network                = module.network.network
    subnetwork             = module.network.subnetwork
    pod_range_name         = module.network.pod_range_name
    service_range_name     = module.network.service_range_name
    master_ipv4_cidr_block = var.master_cidr
    node_service_account   = module.security.service_account_emails["node"]
    node_network_tag       = module.network.node_network_tag
    bastion = {
      name       = module.platform.bastion.name
      zone       = var.zone
      private_ip = module.platform.bastion.private_ip
    }
    artifact_registry = { for k, v in var.repository_names : k => "${var.region}-docker.pkg.dev/${var.project_id}/${v}" }
    sql               = module.data.sql
    redis             = module.data.redis
    filestore         = module.data.filestore
    app_bucket        = module.app.bucket_name
    secrets = {
      app_secret_id       = module.app.secret_id
      eso_service_account = module.security.service_account_emails["eso"]
    }
  }
}
output "vpn" { value = module.vpn.gateway }
output "app_service_account" { value = module.security.service_account_emails["app"] }
output "redis_tls_enabled" { value = var.redis_enabled ? var.redis_tls_enabled : null }

