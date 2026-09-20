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
  source           = "../../modules/20-vpn"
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

