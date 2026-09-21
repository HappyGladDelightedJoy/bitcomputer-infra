module "app" {
  source                 = "../../modules/50-app"
  app_bucket_name        = var.app_bucket_name
  name                   = local.name_prefix
  project_id             = var.project_id
  region                 = var.region
  service_account_emails = module.security.service_account_emails
}
