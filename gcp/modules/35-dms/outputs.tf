output "migration" {
  value = var.enabled ? {
    source_profile      = google_database_migration_service_connection_profile.source[0].name
    destination_profile = google_database_migration_service_connection_profile.destination[0].name
    migration_job       = google_database_migration_service_migration_job.continuous[0].name
    desired_state       = var.desired_state
    databases           = sort(tolist(var.databases))
  } : null
}
