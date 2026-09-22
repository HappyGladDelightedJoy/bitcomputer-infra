output "gcp_handoff" {
  description = "GCP tfvars로 전달할 공개 터널/BGP 정보. PSK는 별도 sensitive 입력입니다."
  value = var.enabled ? {
    peer_interfaces = merge(
      { for i, c in aws_vpn_connection.gcp : tostring(tonumber(i) * 2) => c.tunnel1_address },
      { for i, c in aws_vpn_connection.gcp : tostring(tonumber(i) * 2 + 1) => c.tunnel2_address }
    )
    tunnels = merge(
      { for i, c in aws_vpn_connection.gcp : "gcp-${i}-tunnel-1" => {
        gateway_interface = tonumber(i)
        peer_interface    = tonumber(i) * 2
        local_bgp_ip      = c.tunnel1_cgw_inside_address
        peer_bgp_ip       = c.tunnel1_vgw_inside_address
        bgp_cidr          = c.tunnel1_inside_cidr
        peer_asn          = var.amazon_side_asn
      } },
      { for i, c in aws_vpn_connection.gcp : "gcp-${i}-tunnel-2" => {
        gateway_interface = tonumber(i)
        peer_interface    = tonumber(i) * 2 + 1
        local_bgp_ip      = c.tunnel2_cgw_inside_address
        peer_bgp_ip       = c.tunnel2_vgw_inside_address
        bgp_cidr          = c.tunnel2_inside_cidr
        peer_asn          = var.amazon_side_asn
      } }
    )
  } : null
}
