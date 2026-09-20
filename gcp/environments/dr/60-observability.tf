resource "google_monitoring_alert_policy" "sql_cpu" {
  count                 = var.sql_enabled ? 1 : 0
  project               = var.project_id
  display_name          = "${var.name} SQL CPU"
  combiner              = "OR"
  notification_channels = var.notification_channels
  conditions {
    display_name = "SQL CPU 80% 초과 5분"
    condition_threshold {
      filter          = "resource.type = \"cloudsql_database\" AND metric.type = \"cloudsql.googleapis.com/database/cpu/utilization\" AND resource.label.database_id = \"${var.project_id}:${var.name}-mysql\""
      comparison      = "COMPARISON_GT"
      threshold_value = 0.8
      duration        = "300s"
      aggregations {
        alignment_period   = "60s"
        per_series_aligner = "ALIGN_MEAN"
      }
    }
  }
  alert_strategy { auto_close = "1800s" }
}

