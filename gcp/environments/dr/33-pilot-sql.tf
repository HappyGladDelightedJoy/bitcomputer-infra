module "sql" {
  source            = "../../modules/30-sql"
  project_id        = var.project_id
  name              = local.name_prefix
  region            = var.region
  zone              = var.zone
  network           = module.network.network
  psa_range_name    = module.network.psa_range_name
  enabled           = var.sql_enabled
  create_database   = var.sql_create_database
  tier              = var.sql_tier
  availability_type = var.sql_availability_type
  primary_zone      = var.sql_primary_zone
  secondary_zone    = var.secondary_zone
  database_name     = var.database_name
  depends_on        = [module.network]
}
