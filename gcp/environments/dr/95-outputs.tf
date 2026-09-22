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
    bastion                = module.platform.bastion
    artifact_registry      = { for k, v in var.repository_names : k => "${var.region}-docker.pkg.dev/${var.project_id}/${v}" }
    sql                    = module.sql.database
    dms                    = module.dms.migration
    redis                  = module.redis.cache
    filestore              = module.filestore.share
    app_bucket             = module.app.bucket_name
    secrets = {
      app_secret_id       = module.app.secret_id
      eso_service_account = module.security.service_account_emails["eso"]
    }
  }
}

output "vpn" { value = module.vpn.gateway }
output "app_service_account" { value = module.security.service_account_emails["app"] }
output "redis_tls_enabled" { value = var.redis_enabled ? var.redis_tls_enabled : null }

output "service_handoff" {
  description = "GCP 전용 DR 차트용 비민감 설정. DNS 인증 CNAME은 Route 53에 사전 등록합니다."
  value = merge(module.platform.edge == null ? {
    domain          = null, address_name = null, address = null, certificate_map = null,
    security_policy = null, dns_authorization = []
    } : module.platform.edge, {
    app_service_account       = module.security.service_account_emails["app"]
    app_ksa                   = var.app_kubernetes_service_account
    eso_ksa                   = var.eso_kubernetes_service_account
    filestore_instance        = var.filestore_enabled ? "${var.name}-files" : null
    filestore_zone            = var.zone
    filestore_location        = var.filestore_tier == "REGIONAL" ? var.region : var.zone
    filestore_capacity_gb     = var.filestore_capacity_gb
    redis_tls_enabled         = var.redis_enabled && var.redis_tls_enabled
    workload_identity_enabled = var.enable_workload_identity_bindings
  })
}

output "gitops_handoff" { value = module.gitops.handoff }

output "certificate_handoff" { value = module.platform.certificate }

output "deployment_contract" {
  value = {
    bastion_enabled                   = var.bastion_enabled
    redis_enabled                     = var.redis_enabled
    filestore_enabled                 = var.filestore_enabled
    edge_enabled                      = var.edge_enabled
    certificate_enabled               = var.certificate_enabled
    gitops_enabled                    = var.gitops_enabled
    gitops_repository_enabled         = var.gitops_repository_enabled
    enable_workload_identity_bindings = var.enable_workload_identity_bindings
    dms_lifecycle_phase               = var.dms_lifecycle_phase
  }
}
