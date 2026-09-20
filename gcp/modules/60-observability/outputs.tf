output "sql_cpu_alert_count" { value = length(google_monitoring_alert_policy.sql_cpu) }
