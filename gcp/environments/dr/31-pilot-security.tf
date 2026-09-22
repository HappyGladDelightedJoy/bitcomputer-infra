module "security" {
  source                            = "../../modules/20-security"
  bastion_iam_profile               = var.bastion_iam_profile
  app_kubernetes_service_account    = var.app_kubernetes_service_account
  enable_workload_identity_bindings = var.enable_workload_identity_bindings
  eso_kubernetes_service_account    = var.eso_kubernetes_service_account
  name                              = local.name_prefix
  operator_members                  = var.operator_members
  project_id                        = var.project_id
  region                            = var.region
  repository_names                  = var.repository_names
  tools_bucket_name                 = var.tools_bucket_name
  sql_enabled                       = var.sql_enabled
}
