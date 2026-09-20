module "gitops" {
  source                            = "../../modules/45-gitops"
  enabled                           = var.gitops_enabled
  repository_enabled                = var.gitops_repository_enabled
  project_id                        = var.project_id
  region                            = var.region
  name                              = var.name
  repository_url                    = var.gitops_repository_url
  repository_name                   = var.gitops_repository_name
  repository_names                  = var.repository_names
  enable_workload_identity_bindings = var.enable_workload_identity_bindings
  kubernetes_service_account        = var.gitops_kubernetes_service_account
}
