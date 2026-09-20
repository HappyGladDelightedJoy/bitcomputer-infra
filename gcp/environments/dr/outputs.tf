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
    node_service_account   = google_service_account.workload["node"].email
    node_network_tag       = module.network.node_network_tag
    bastion = {
      name       = google_compute_instance.bastion.name
      zone       = var.zone
      private_ip = google_compute_instance.bastion.network_interface[0].network_ip
    }
    artifact_registry = { for k, v in var.repository_names : k => "${var.region}-docker.pkg.dev/${var.project_id}/${v}" }
    sql               = module.data.sql
    redis             = module.data.redis
    filestore         = module.data.filestore
    app_bucket        = google_storage_bucket.app.name
    secrets = {
      app_secret_id       = google_secret_manager_secret.app.secret_id
      eso_service_account = google_service_account.workload["eso"].email
    }
  }
}
output "vpn" { value = module.vpn.gateway }
output "app_service_account" { value = google_service_account.workload["app"].email }
output "redis_tls_enabled" { value = var.redis_enabled ? var.redis_tls_enabled : null }

