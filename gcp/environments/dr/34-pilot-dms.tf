module "dms" {
  source                    = "../../modules/35-dms"
  project_id                = var.project_id
  name                      = local.name_prefix
  region                    = var.region
  network                   = module.network.network
  enabled                   = var.dms_enabled
  desired_state             = var.dms_lifecycle_phase == "PREPARED" ? "NOT_STARTED" : "RUNNING"
  source_database           = var.external_source
  source_password           = var.replication_password
  source_client_certificate = var.replication_client_certificate
  source_client_key         = var.replication_client_key
  destination_instance_name = var.sql_enabled ? module.sql.database.instance_name : null
  databases                 = [var.database_name]
  depends_on                = [module.vpn, module.sql]
}
