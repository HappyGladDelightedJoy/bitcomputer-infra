mock_provider "google" {}
variables {
  project_id = "unit-test-project"
  name       = "test-dr"
}
run "disabled_sql" {
  command = plan
  module { source = "../../modules/60-observability" }
  assert {
    condition     = output.sql_cpu_alert_count == 0 && output.sql_replica_alert_count == 0
    error_message = "Disabled SQL must have no alerts."
  }
}
run "primary_no_replication_alerts" {
  command = plan
  module { source = "../../modules/60-observability" }
  variables { sql_enabled = true }
  assert {
    condition     = output.sql_replica_alert_count == 0 && output.sql_cpu_alert_count == 1
    error_message = "Primary must not have replica-only alerts."
  }
}
run "replica_scoped_alerts" {
  command = plan
  module { source = "../../modules/60-observability" }
  variables {
    sql_enabled                       = true
    sql_role                          = "replica"
    sql_replica_lag_threshold_seconds = 120
    notification_channels             = ["projects/unit-test-project/notificationChannels/123"]
  }
  assert {
    condition     = output.sql_replica_alert_count == 3 && alltrue([for p in [google_monitoring_alert_policy.sql_cpu[0], google_monitoring_alert_policy.sql_replica_lag[0], google_monitoring_alert_policy.sql_replica_stopped[0]] : strcontains(p.conditions[0].condition_threshold[0].filter, "unit-test-project:test-dr-mysql") && p.notification_channels == tolist(["projects/unit-test-project/notificationChannels/123"])])
    error_message = "Alerts must target this SQL instance and notify configured channels."
  }
  assert {
    condition     = google_monitoring_alert_policy.sql_replica_lag[0].conditions[0].condition_threshold[0].threshold_value == 120 && google_monitoring_alert_policy.sql_replica_lag[0].conditions[0].condition_threshold[0].comparison == "COMPARISON_GT" && google_monitoring_alert_policy.sql_replica_stopped[0].conditions[0].condition_threshold[0].comparison == "COMPARISON_LT" && google_monitoring_alert_policy.sql_replica_stopped[0].conditions[0].condition_threshold[0].threshold_value == 0
    error_message = "Positive lag exceeds RPO; negative lag means inactive replication."
  }
  assert {
    condition     = google_monitoring_alert_policy.sql_replica_stopped[0].conditions[0].condition_threshold[0].aggregations[0].per_series_aligner == "ALIGN_MIN" && strcontains(google_monitoring_alert_policy.sql_replica_missing[0].conditions[0].condition_absent[0].filter, "unit-test-project:test-dr-mysql") && google_monitoring_alert_policy.sql_replica_missing[0].conditions[0].condition_absent[0].duration == "600s"
    error_message = "Do not average away negative samples; missing telemetry must be independently detected."
  }
}
