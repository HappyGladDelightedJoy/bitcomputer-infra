module "vpn" {
  source           = "../../modules/25-vpn"
  project_id       = var.project_id
  name             = local.name_prefix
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
