resource "google_database_migration_service_connection_profile" "source" {
  count                 = var.enabled ? 1 : 0
  project               = var.project_id
  location              = var.region
  connection_profile_id = "${var.name}-aws-mysql"
  display_name          = "${var.name} AWS RDS MySQL"
  deletion_policy       = "PREVENT"

  mysql {
    host     = var.source_database.host
    port     = var.source_database.port
    username = var.source_database.username
    password = var.source_password
    ssl {
      type               = var.source_client_certificate == null ? "SERVER_ONLY" : "SERVER_CLIENT"
      ca_certificate     = var.source_database.ca_certificate
      client_certificate = var.source_client_certificate
      client_key         = var.source_client_key
    }
  }

  lifecycle { prevent_destroy = true }
}

resource "google_database_migration_service_connection_profile" "destination" {
  count                 = var.enabled ? 1 : 0
  project               = var.project_id
  location              = var.region
  connection_profile_id = "${var.name}-cloudsql"
  display_name          = "${var.name} Cloud SQL MySQL"
  deletion_policy       = "PREVENT"

  mysql { cloud_sql_id = var.destination_instance_name }

  lifecycle { prevent_destroy = true }
}

resource "google_database_migration_service_migration_job" "continuous" {
  count            = var.enabled ? 1 : 0
  project          = var.project_id
  location         = var.region
  migration_job_id = "${var.name}-continuous"
  display_name     = "${var.name} continuous replication"
  source           = google_database_migration_service_connection_profile.source[0].name
  destination      = google_database_migration_service_connection_profile.destination[0].name
  type             = "CONTINUOUS"
  desired_state    = var.desired_state
  dump_type        = "LOGICAL"
  stop_on_warnings = true
  deletion_policy  = "PREVENT"

  vpc_peering_connectivity { vpc = var.network }

  objects_config {
    source_objects_config {
      objects_selection_type = "SPECIFIED_OBJECTS"
      dynamic "object_configs" {
        for_each = var.databases
        content {
          object_identifier {
            type     = "DATABASE"
            database = object_configs.value
          }
        }
      }
    }
  }

  lifecycle { prevent_destroy = true }
}
