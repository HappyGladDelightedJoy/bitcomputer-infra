module "network" {
  source                = "../../modules/10-network"
  project_id            = var.project_id
  name                  = local.name_prefix
  region                = var.region
  app_cidr              = var.app_cidr
  pod_cidr              = var.pod_cidr
  service_cidr          = var.service_cidr
  psa_cidr              = var.psa_cidr
  master_cidr           = var.master_cidr
  aws_cidrs             = var.aws_cidrs
  gateway_backend_ports = var.gateway_backend_ports
}
