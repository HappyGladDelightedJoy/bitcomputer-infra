output "gateway" {
  value = var.enabled ? {
    name               = google_compute_ha_vpn_gateway.main[0].name
    interfaces         = google_compute_ha_vpn_gateway.main[0].vpn_interfaces
    router_asn         = var.router_asn
    advertised_cidrs   = var.advertised_cidrs
    accepted_aws_cidrs = var.aws_cidrs
    tunnel_names       = [for t in google_compute_vpn_tunnel.aws : t.name]
  } : null
}

