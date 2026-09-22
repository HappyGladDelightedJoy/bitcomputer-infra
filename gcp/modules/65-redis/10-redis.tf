locals {
  secondary_zone = coalesce(var.secondary_zone, var.zone == "${var.region}-a" ? "${var.region}-b" : "${var.region}-a")
}

resource "google_redis_instance" "cache" {
  count                   = var.enabled ? 1 : 0
  project                 = var.project_id
  name                    = "${var.name}-redis"
  region                  = var.region
  tier                    = var.tier
  location_id             = coalesce(var.primary_zone, var.zone)
  alternative_location_id = var.tier == "STANDARD_HA" ? local.secondary_zone : null
  memory_size_gb          = var.memory_gb
  redis_version           = "REDIS_7_2"
  authorized_network      = var.network
  connect_mode            = "PRIVATE_SERVICE_ACCESS"
  reserved_ip_range       = var.psa_range_name
  auth_enabled            = true
  deletion_policy         = "PREVENT"
  transit_encryption_mode = var.tls_enabled ? "SERVER_AUTHENTICATION" : "DISABLED"
  lifecycle { prevent_destroy = true }
}
