resource "google_compute_firewall" "deny_egress" {
  project            = var.project_id
  name               = "${var.name}-deny-internet"
  network            = google_compute_network.main.id
  direction          = "EGRESS"
  priority           = 65534
  destination_ranges = ["0.0.0.0/0"]
  deny { protocol = "all" }
  log_config { metadata = "EXCLUDE_ALL_METADATA" }
}
resource "google_compute_firewall" "private_apis" {
  project            = var.project_id
  name               = "${var.name}-google-apis"
  network            = google_compute_network.main.id
  direction          = "EGRESS"
  priority           = 1000
  destination_ranges = ["199.36.153.8/30"]
  allow {
    protocol = "tcp"
    ports    = ["443"]
  }
}
resource "google_compute_firewall" "private_egress" {
  project            = var.project_id
  name               = "${var.name}-private-egress"
  network            = google_compute_network.main.id
  direction          = "EGRESS"
  priority           = 1000
  destination_ranges = local.cidrs
  allow { protocol = "all" }
}
resource "google_compute_firewall" "metadata" {
  project            = var.project_id
  name               = "${var.name}-metadata"
  network            = google_compute_network.main.id
  direction          = "EGRESS"
  priority           = 1000
  destination_ranges = ["169.254.169.254/32"]
  allow {
    protocol = "tcp"
    ports    = ["53", "80"]
  }
  allow {
    protocol = "udp"
    ports    = ["53", "123"]
  }
}
resource "google_compute_firewall" "iap_ssh" {
  project       = var.project_id
  name          = "${var.name}-iap-ssh"
  network       = google_compute_network.main.id
  source_ranges = ["35.235.240.0/20"]
  target_tags   = [local.bastion_tag]
  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
}
resource "google_compute_firewall" "node_internal" {
  project       = var.project_id
  name          = "${var.name}-node-internal"
  network       = google_compute_network.main.id
  source_ranges = [var.app_cidr, var.pod_cidr]
  target_tags   = [local.node_tag]
  allow { protocol = "tcp" }
  allow { protocol = "udp" }
  allow { protocol = "icmp" }
}
resource "google_compute_firewall" "control_plane" {
  project       = var.project_id
  name          = "${var.name}-control-plane"
  network       = google_compute_network.main.id
  source_ranges = [var.master_cidr]
  target_tags   = [local.node_tag]
  allow {
    protocol = "tcp"
    ports    = ["443", "10250"]
  }
}
resource "google_compute_firewall" "gateway_probes" {
  project       = var.project_id
  name          = "${var.name}-gateway-probes"
  network       = google_compute_network.main.id
  source_ranges = ["35.191.0.0/16", "130.211.0.0/22"]
  target_tags   = [local.node_tag]
  allow {
    protocol = "tcp"
    ports    = var.gateway_backend_ports
  }
}

