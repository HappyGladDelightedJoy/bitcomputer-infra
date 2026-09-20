locals {
  peers = var.enabled ? var.peer_interfaces : {}
  return_routes = var.enabled ? {
    for pair in setproduct(keys(var.route_table_ids), var.remote_cidrs) : "${pair[0]}:${pair[1]}" => {
      table = var.route_table_ids[pair[0]]
      cidr  = pair[1]
    }
  } : {}
}
resource "aws_vpn_gateway" "main" {
  count           = var.enabled ? 1 : 0
  vpc_id          = var.vpc_id
  amazon_side_asn = var.amazon_side_asn
  tags            = merge(var.common_tags, { Name = "${var.name_prefix}-gcp-vgw" })
}
resource "aws_customer_gateway" "gcp" {
  for_each   = local.peers
  bgp_asn    = var.peer_asn
  ip_address = each.value
  type       = "ipsec.1"
  tags       = merge(var.common_tags, { Name = "${var.name_prefix}-gcp-${each.key}" })
}
# GCP interface당 AWS 터널 두 개. VGW는 ECMP 대신 경로 우선순위로 전환합니다.
resource "aws_vpn_connection" "gcp" {
  for_each                             = local.peers
  customer_gateway_id                  = aws_customer_gateway.gcp[each.key].id
  vpn_gateway_id                       = aws_vpn_gateway.main[0].id
  type                                 = "ipsec.1"
  static_routes_only                   = false
  tunnel1_inside_cidr                  = var.tunnel_inside_cidrs["gcp-${each.key}-tunnel-1"]
  tunnel2_inside_cidr                  = var.tunnel_inside_cidrs["gcp-${each.key}-tunnel-2"]
  tunnel1_preshared_key                = lookup(var.shared_secrets, "gcp-${each.key}-tunnel-1", null)
  tunnel2_preshared_key                = lookup(var.shared_secrets, "gcp-${each.key}-tunnel-2", null)
  tunnel1_ike_versions                 = ["ikev2"]
  tunnel2_ike_versions                 = ["ikev2"]
  tunnel1_phase1_encryption_algorithms = ["AES256"]
  tunnel2_phase1_encryption_algorithms = ["AES256"]
  tunnel1_phase2_encryption_algorithms = ["AES256"]
  tunnel2_phase2_encryption_algorithms = ["AES256"]
  tunnel1_phase1_integrity_algorithms  = ["SHA2-256"]
  tunnel2_phase1_integrity_algorithms  = ["SHA2-256"]
  tunnel1_phase2_integrity_algorithms  = ["SHA2-256"]
  tunnel2_phase2_integrity_algorithms  = ["SHA2-256"]
  tunnel1_phase1_dh_group_numbers      = [14]
  tunnel2_phase1_dh_group_numbers      = [14]
  tunnel1_phase2_dh_group_numbers      = [14]
  tunnel2_phase2_dh_group_numbers      = [14]
  tunnel1_startup_action               = "start"
  tunnel2_startup_action               = "start"
  tags                                 = merge(var.common_tags, { Name = "${var.name_prefix}-gcp-${each.key}" })
}
# Propagation 대신 명시한 GCP 범위만 경로로 등록합니다.
resource "aws_route" "gcp" {
  for_each               = local.return_routes
  route_table_id         = each.value.table
  destination_cidr_block = each.value.cidr
  gateway_id             = aws_vpn_gateway.main[0].id
}
