locals {
  secondary_zone = coalesce(var.secondary_zone, var.zone == "${var.region}-a" ? "${var.region}-b" : "${var.region}-a")
}
resource "google_sql_source_representation_instance" "source" {
  count              = var.external_source != null ? 1 : 0
  project            = var.project_id
  name               = "${var.name}-external-source"
  region             = var.region
  database_version   = var.external_source.database_version
  host               = var.external_source.host
  port               = var.external_source.port
  username           = var.external_source.username
  password           = var.replication_password
  dump_file_path     = var.external_source.dump_file_path
  ca_certificate     = var.external_source.ca_certificate
  client_certificate = var.replication_client_certificate
  client_key         = var.replication_client_key
  deletion_policy    = "PREVENT"
  lifecycle { prevent_destroy = true }
}
resource "google_sql_database_instance" "mysql" {
  count                = var.sql_enabled ? 1 : 0
  project              = var.project_id
  name                 = "${var.name}-mysql"
  region               = var.region
  database_version     = "MYSQL_8_4"
  master_instance_name = var.sql_role == "replica" ? google_sql_source_representation_instance.source[0].name : null
  deletion_protection  = true
  # 최신 external sync API는 source 자격 증명과 masterInstanceName을 사용합니다.
  # verifyExternalSyncSettings/startExternalSync는 운영자가 수행합니다.
  settings {
    tier                        = var.sql_tier
    edition                     = "ENTERPRISE"
    availability_type           = var.sql_availability_type
    disk_type                   = "PD_SSD"
    disk_size                   = 100
    disk_autoresize             = true
    deletion_protection_enabled = true
    activation_policy           = "ALWAYS"
    location_preference {
      zone           = coalesce(var.sql_primary_zone, var.zone)
      secondary_zone = var.sql_availability_type == "REGIONAL" ? local.secondary_zone : null
    }
    ip_configuration {
      ipv4_enabled       = false
      private_network    = var.network
      allocated_ip_range = var.psa_range_name
      ssl_mode           = "ENCRYPTED_ONLY"
    }
    dynamic "backup_configuration" {
      for_each = var.sql_role == "primary" ? [1] : []
      content {
        enabled            = true
        binary_log_enabled = true
        start_time         = "18:00"
        backup_retention_settings {
          retained_backups = 7
          retention_unit   = "COUNT"
        }
      }
    }
    dynamic "maintenance_window" {
      for_each = var.sql_role == "primary" ? [1] : []
      content {
        day          = 7
        hour         = 18
        update_track = "stable"
      }
    }
  }
  lifecycle { prevent_destroy = true }
}
resource "google_sql_database" "mysql" {
  count           = var.sql_enabled && var.external_source == null ? 1 : 0
  project         = var.project_id
  name            = var.database_name
  instance        = google_sql_database_instance.mysql[0].name
  charset         = "utf8mb4"
  collation       = "utf8mb4_0900_ai_ci"
  deletion_policy = "ABANDON"
  lifecycle { prevent_destroy = true }
}
