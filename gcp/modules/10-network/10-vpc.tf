locals {
  cidrs = concat([var.app_cidr, var.pod_cidr, var.service_cidr, var.psa_cidr, var.master_cidr], var.aws_cidrs)
  # IPv4 정수 구간으로 CIDR 중복을 검사합니다.
  ranges = [for c in local.cidrs : {
    first = try(sum([for i, octet in split(".", cidrhost(c, 0)) : tonumber(octet) * pow(256, 3 - i)]), -1)
    last  = try(sum([for i, octet in split(".", cidrhost(c, -1)) : tonumber(octet) * pow(256, 3 - i)]), -1)
  }]
  private_ranges = [
    { first = 167772160, last = 184549375 },
    { first = 2886729728, last = 2887778303 },
    { first = 3232235520, last = 3232301055 }
  ]
  node_tag    = "${var.name}-node"
  bastion_tag = "${var.name}-bastion"
}
resource "google_compute_network" "main" {
  project                         = var.project_id
  name                            = "${var.name}-vpc"
  auto_create_subnetworks         = false
  routing_mode                    = "GLOBAL"
  delete_default_routes_on_create = true
  lifecycle {
    precondition {
      condition     = alltrue([for c in local.cidrs : can(cidrnetmask(c))]) && alltrue([for r in local.ranges : anytrue([for p in local.private_ranges : r.first >= p.first && r.last <= p.last])])
      error_message = "모든 로컬/AWS CIDR은 유효한 RFC1918 IPv4 범위여야 합니다."
    }
    precondition {
      condition     = alltrue(flatten([for i, a in local.ranges : [for j, b in local.ranges : i >= j || a.last < b.first || b.last < a.first]]))
      error_message = "앱/Pod/Service/PSA/제어 영역/AWS CIDR은 서로 겹칠 수 없습니다."
    }
  }
}
resource "google_compute_subnetwork" "app" {
  project                  = var.project_id
  name                     = "${var.name}-app"
  region                   = var.region
  network                  = google_compute_network.main.id
  ip_cidr_range            = var.app_cidr
  private_ip_google_access = true
  stack_type               = "IPV4_ONLY"
  secondary_ip_range {
    range_name    = "pods"
    ip_cidr_range = var.pod_cidr
  }
  secondary_ip_range {
    range_name    = "services"
    ip_cidr_range = var.service_cidr
  }
  log_config {
    aggregation_interval = "INTERVAL_10_MIN"
    flow_sampling        = 0.1
    metadata             = "EXCLUDE_ALL_METADATA"
  }
}
resource "google_compute_route" "google_apis" {
  project          = var.project_id
  name             = "${var.name}-private-google-apis"
  network          = google_compute_network.main.id
  dest_range       = "199.36.153.8/30"
  next_hop_gateway = "default-internet-gateway"
  priority         = 100
}
resource "google_compute_global_address" "psa" {
  project       = var.project_id
  name          = "${var.name}-psa"
  purpose       = "VPC_PEERING"
  address_type  = "INTERNAL"
  prefix_length = try(tonumber(split("/", var.psa_cidr)[1]), 16)
  address       = try(cidrhost(var.psa_cidr, 0), "10.90.0.0")
  network       = google_compute_network.main.id
}
resource "google_service_networking_connection" "psa" {
  network                 = google_compute_network.main.id
  service                 = "servicenetworking.googleapis.com"
  reserved_peering_ranges = [google_compute_global_address.psa.name]
  deletion_policy         = "ABANDON"
  lifecycle { prevent_destroy = true }
}
resource "google_compute_network_peering_routes_config" "psa" {
  project              = var.project_id
  peering              = google_service_networking_connection.psa.peering
  network              = google_compute_network.main.name
  import_custom_routes = true
  export_custom_routes = true
}

