module "redis" {
  source         = "../../modules/65-redis"
  project_id     = var.project_id
  name           = local.name_prefix
  region         = var.region
  zone           = var.zone
  network        = module.network.network
  psa_range_name = module.network.psa_range_name
  enabled        = var.redis_enabled
  memory_gb      = var.redis_memory_gb
  tls_enabled    = var.redis_tls_enabled
  tier           = var.redis_tier
  primary_zone   = var.redis_primary_zone
  secondary_zone = var.secondary_zone
  depends_on     = [module.network]
}

module "filestore" {
  source         = "../../modules/66-filestore"
  project_id     = var.project_id
  name           = local.name_prefix
  region         = var.region
  zone           = var.zone
  network        = module.network.network
  psa_range_name = module.network.psa_range_name
  client_cidrs   = [var.app_cidr, var.pod_cidr]
  admin_cidr     = var.filestore_enabled && module.platform.bastion_private_ip != null ? "${module.platform.bastion_private_ip}/32" : null
  enabled        = var.filestore_enabled
  tier           = var.filestore_tier
  capacity_gb    = var.filestore_capacity_gb
  depends_on     = [module.network, module.platform]
}
