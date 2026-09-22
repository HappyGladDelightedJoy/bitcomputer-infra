output "database" {
  value = var.enabled ? {
    instance_name   = google_sql_database_instance.mysql[0].name
    connection_name = google_sql_database_instance.mysql[0].connection_name
    private_ip      = google_sql_database_instance.mysql[0].private_ip_address
    database_name   = var.database_name
    role            = "primary"
  } : null
}
