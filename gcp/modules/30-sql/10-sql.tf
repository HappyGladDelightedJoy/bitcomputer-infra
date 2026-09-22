locals {
  secondary_zone = coalesce(var.secondary_zone, var.zone == "${var.region}-a" ? "${var.region}-b" : "${var.region}-a")
}

resource "google_sql_database_instance" "mysql" {
  count               = var.enabled ? 1 : 0
  project             = var.project_id
  name                = "${var.name}-mysql"
  region              = var.region
  database_version    = "MYSQL_8_4"
  deletion_protection = true

  settings {
    tier                        = var.tier
    edition                     = "ENTERPRISE"
    availability_type           = var.availability_type
    disk_type                   = "PD_SSD"
    disk_size                   = 100
    disk_autoresize             = true
    deletion_protection_enabled = true
    activation_policy           = "ALWAYS"

    location_preference {
      zone           = coalesce(var.primary_zone, var.zone)
      secondary_zone = var.availability_type == "REGIONAL" ? local.secondary_zone : null
    }

    ip_configuration {
      ipv4_enabled       = false
      private_network    = var.network
      allocated_ip_range = var.psa_range_name
      ssl_mode           = "ENCRYPTED_ONLY"
    }

    backup_configuration {
      enabled                        = !var.dms_replica_mode
      binary_log_enabled             = true
      start_time                     = "18:00"
      transaction_log_retention_days = var.transaction_log_retention_days
      backup_retention_settings {
        retained_backups = 7
        retention_unit   = "COUNT"
      }
    }

    database_flags {
      name  = "binlog_row_image"
      value = "full"
    }

    database_flags {
      name  = "binlog_expire_logs_seconds"
      value = tostring(var.binlog_expire_logs_seconds)
    }

    maintenance_window {
      day          = 7
      hour         = 18
      update_track = "stable"
    }
  }

  lifecycle { prevent_destroy = true }
}

resource "google_sql_database" "mysql" {
  count           = var.enabled && var.create_database ? 1 : 0
  project         = var.project_id
  name            = var.database_name
  instance        = google_sql_database_instance.mysql[0].name
  charset         = "utf8mb4"
  collation       = "utf8mb4_0900_ai_ci"
  deletion_policy = "ABANDON"
  lifecycle { prevent_destroy = true }
}
