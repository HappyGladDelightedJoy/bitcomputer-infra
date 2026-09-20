output "sql_cpu_alert_count" { value = length(google_monitoring_alert_policy.sql_cpu) }
output "sql_replica_alert_count" {
  value = length(google_monitoring_alert_policy.sql_replica_lag) + length(google_monitoring_alert_policy.sql_replica_stopped) + length(google_monitoring_alert_policy.sql_replica_missing)
}
