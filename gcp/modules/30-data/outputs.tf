output "sql" {
  value = var.sql_enabled ? {
    instance_name   = google_sql_database_instance.mysql[0].name
    connection_name = google_sql_database_instance.mysql[0].connection_name
    private_ip      = google_sql_database_instance.mysql[0].private_ip_address
    database_name   = var.database_name
    role            = var.sql_role == "replica" ? "external_replica" : "primary"
  } : null
}
output "redis" {
  value = var.redis_enabled ? {
    host = google_redis_instance.cache[0].host
    port = google_redis_instance.cache[0].port
  } : null
}
output "filestore" {
  value = var.filestore_enabled ? {
    location   = google_filestore_instance.shared[0].location
    ip_address = google_filestore_instance.shared[0].networks[0].ip_addresses[0]
    file_share = google_filestore_instance.shared[0].file_shares[0].name
  } : null
}
