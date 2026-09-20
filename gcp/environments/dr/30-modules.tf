module "network" {
  source                = "../../modules/10-network"
  project_id            = var.project_id
  name                  = var.name
  region                = var.region
  app_cidr              = var.app_cidr
  pod_cidr              = var.pod_cidr
  service_cidr          = var.service_cidr
  psa_cidr              = var.psa_cidr
  master_cidr           = var.master_cidr
  aws_cidrs             = var.aws_cidrs
  gateway_backend_ports = var.gateway_backend_ports
}
module "vpn" {
  source           = "../../modules/25-vpn"
  project_id       = var.project_id
  name             = var.name
  region           = var.region
  network          = module.network.network
  enabled          = var.vpn_enabled
  router_asn       = var.router_asn
  advertised_cidrs = module.network.advertised_cidrs
  aws_cidrs        = var.aws_cidrs
  peer_interfaces  = var.peer_interfaces
  tunnels          = var.tunnels
  shared_secrets   = var.shared_secrets
}


module "data" {
  source                         = "../../modules/30-data"
  project_id                     = var.project_id
  name                           = var.name
  region                         = var.region
  zone                           = var.zone
  network                        = module.network.network
  psa_range_name                 = module.network.psa_range_name
  client_cidrs                   = [var.app_cidr, var.pod_cidr]
  filestore_admin_cidr           = "${module.platform.bastion_private_ip}/32"
  sql_enabled                    = var.sql_enabled
  sql_role                       = var.sql_role
  sql_tier                       = var.sql_tier
  sql_availability_type          = var.sql_availability_type
  sql_primary_zone               = var.sql_primary_zone
  secondary_zone                 = var.secondary_zone
  redis_tier                     = var.redis_tier
  redis_primary_zone             = var.redis_primary_zone
  database_name                  = var.database_name
  external_source                = var.external_source
  replication_password           = var.replication_password
  replication_client_certificate = var.replication_client_certificate
  replication_client_key         = var.replication_client_key
  redis_enabled                  = var.redis_enabled
  redis_memory_gb                = var.redis_memory_gb
  redis_tls_enabled              = var.redis_tls_enabled
  filestore_enabled              = var.filestore_enabled
  filestore_tier                 = var.filestore_tier
  filestore_capacity_gb          = var.filestore_capacity_gb
  depends_on                     = [module.network]
}

module "security" {
  source                            = "../../modules/20-security"
  app_kubernetes_service_account    = var.app_kubernetes_service_account
  enable_workload_identity_bindings = var.enable_workload_identity_bindings
  eso_kubernetes_service_account    = var.eso_kubernetes_service_account
  name                              = var.name
  operator_members                  = var.operator_members
  project_id                        = var.project_id
  region                            = var.region
  repository_names                  = var.repository_names
  tools_bucket_name                 = var.tools_bucket_name
  sql_enabled                       = var.sql_enabled
}

module "bastion_access" {
  source           = "../../modules/20-security/instance-access"
  bastion_name     = "${var.name}-bastion"
  operator_members = var.operator_members
  project_id       = var.project_id
  zone             = var.zone
  region           = var.region
  # Wait for creation; the shared input name keeps identity/platform dependencies acyclic.
  depends_on = [module.platform]
}

module "platform" {
  source                  = "../../modules/40-platform"
  app_cidr                = var.app_cidr
  bastion_image           = var.bastion_image
  bastion_machine_type    = var.bastion_machine_type
  bastion_network_tag     = module.network.bastion_network_tag
  bastion_service_account = module.security.service_account_emails["bastion"]
  name                    = var.name
  project_id              = var.project_id
  region                  = var.region
  subnetwork              = module.network.subnetwork
  zone                    = var.zone
  service_domain          = var.service_domain
}

module "app" {
  source                 = "../../modules/50-app"
  app_bucket_name        = var.app_bucket_name
  name                   = var.name
  project_id             = var.project_id
  region                 = var.region
  service_account_emails = module.security.service_account_emails
}

module "observability" {
  source                            = "../../modules/60-observability"
  name                              = var.name
  notification_channels             = var.notification_channels
  project_id                        = var.project_id
  sql_enabled                       = var.sql_enabled
  sql_role                          = var.sql_role
  sql_replica_lag_threshold_seconds = var.sql_replica_lag_threshold_seconds
}
