module "gcp_vpn" {
  source          = "../../modules/25-vpn"
  name_prefix     = local.name_prefix
  common_tags     = local.common_tags
  enabled         = var.enable_gcp_vpn
  vpc_id          = module.network.vpc_id
  route_table_ids = { data = module.network.private_data_route_table_id }
  remote_cidrs    = setunion(var.gcp_replication_cidrs, var.gcp_file_failback_cidrs)
  peer_interfaces = var.gcp_vpn_interfaces
  peer_asn        = var.gcp_router_asn
  amazon_side_asn = var.aws_vpn_asn
  shared_secrets  = var.gcp_vpn_shared_secrets
}
output "gcp_vpn_handoff" { value = module.gcp_vpn.gcp_handoff }
