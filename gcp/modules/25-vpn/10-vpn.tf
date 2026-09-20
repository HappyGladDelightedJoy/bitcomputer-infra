locals {
  active_tunnels = var.enabled && length(var.peer_interfaces) > 0 ? var.tunnels : {}
}
resource "google_compute_ha_vpn_gateway" "main" {
  count   = var.enabled ? 1 : 0
  project = var.project_id
  name    = "${var.name}-vpn"
  region  = var.region
  network = var.network
}
resource "google_compute_router" "main" {
  count   = var.enabled ? 1 : 0
  project = var.project_id
  name    = "${var.name}-router"
  region  = var.region
  network = var.network
  bgp {
    asn            = var.router_asn
    advertise_mode = "CUSTOM"
    dynamic "advertised_ip_ranges" {
      for_each = toset(var.advertised_cidrs)
      content { range = advertised_ip_ranges.value }
    }
  }
}
resource "google_compute_external_vpn_gateway" "aws" {
  count           = var.enabled && length(var.peer_interfaces) > 0 ? 1 : 0
  project         = var.project_id
  name            = "${var.name}-aws-peer"
  redundancy_type = length(var.peer_interfaces) == 4 ? "FOUR_IPS_REDUNDANCY" : "TWO_IPS_REDUNDANCY"
  dynamic "interface" {
    for_each = var.peer_interfaces
    content {
      id         = tonumber(interface.key)
      ip_address = interface.value
    }
  }
}
resource "google_compute_vpn_tunnel" "aws" {
  for_each                        = local.active_tunnels
  project                         = var.project_id
  name                            = "${var.name}-${each.key}"
  region                          = var.region
  vpn_gateway                     = google_compute_ha_vpn_gateway.main[0].id
  vpn_gateway_interface           = each.value.gateway_interface
  peer_external_gateway           = google_compute_external_vpn_gateway.aws[0].id
  peer_external_gateway_interface = each.value.peer_interface
  shared_secret                   = lookup(var.shared_secrets, each.key, null)
  ike_version                     = 2
  router                          = google_compute_router.main[0].id
}
resource "google_compute_router_interface" "aws" {
  for_each   = local.active_tunnels
  project    = var.project_id
  name       = "${var.name}-${each.key}"
  region     = var.region
  router     = google_compute_router.main[0].name
  ip_range   = "${each.value.local_bgp_ip}/30"
  vpn_tunnel = google_compute_vpn_tunnel.aws[each.key].name
}
resource "google_compute_router_route_policy" "aws_import" {
  count   = var.enabled ? 1 : 0
  project = var.project_id
  region  = var.region
  router  = google_compute_router.main[0].name
  name    = "${var.name}-aws-only"
  type    = "ROUTE_POLICY_TYPE_IMPORT"
  dynamic "terms" {
    for_each = length(var.aws_cidrs) > 0 ? [1] : []
    content {
      priority = 10
      match { expression = "destination.inAnyRange([${join(", ", [for c in var.aws_cidrs : "prefix('${c}').orLonger()"])}])" }
      actions { expression = "accept()" }
    }
  }
  terms {
    priority = 1000
    match { expression = "destination.inAnyRange([prefix('0.0.0.0/0').orLonger(), prefix('::/0').orLonger()])" }
    actions { expression = "drop()" }
  }
}
resource "google_compute_router_peer" "aws" {
  for_each        = local.active_tunnels
  project         = var.project_id
  name            = "${var.name}-${each.key}"
  region          = var.region
  router          = google_compute_router.main[0].name
  interface       = google_compute_router_interface.aws[each.key].name
  ip_address      = each.value.local_bgp_ip
  peer_ip_address = each.value.peer_bgp_ip
  peer_asn        = each.value.peer_asn
  enable_ipv6     = false
  import_policies = [google_compute_router_route_policy.aws_import[0].name]
}

