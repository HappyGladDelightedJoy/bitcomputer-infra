locals {
  sql_replica_alerts_enabled = var.sql_enabled && var.sql_role == "replica"
  sql_replica_lag_filter     = "resource.type = \"cloudsql_database\" AND metric.type = \"cloudsql.googleapis.com/database/replication/replica_lag\" AND resource.label.database_id = \"${var.project_id}:${var.name}-mysql\""
}

resource "google_monitoring_alert_policy" "sql_replica_lag" {
  count                 = local.sql_replica_alerts_enabled ? 1 : 0
  project               = var.project_id
  display_name          = "${var.name} SQL replica lag"
  combiner              = "OR"
  notification_channels = var.notification_channels
  documentation {
    content   = "외부 source, VPN 및 복제 상태를 확인합니다. 승격과 DNS 변경은 별도 수동 판단이 필요합니다."
    mime_type = "text/markdown"
  }
  conditions {
    display_name = "복제 지연 임계값 초과"
    condition_threshold {
      filter          = local.sql_replica_lag_filter
      comparison      = "COMPARISON_GT"
      threshold_value = var.sql_replica_lag_threshold_seconds
      duration        = "300s"
      aggregations {
        alignment_period   = "60s"
        per_series_aligner = "ALIGN_MAX"
      }
    }
  }
  alert_strategy { auto_close = "1800s" }
}
resource "google_monitoring_alert_policy" "sql_replica_stopped" {
  count                 = local.sql_replica_alerts_enabled ? 1 : 0
  project               = var.project_id
  display_name          = "${var.name} SQL replica stopped"
  combiner              = "OR"
  notification_channels = var.notification_channels
  documentation {
    content   = "외부 source, VPN 및 복제 상태를 확인합니다. 승격과 DNS 변경은 별도 수동 판단이 필요합니다."
    mime_type = "text/markdown"
  }
  conditions {
    display_name = "복제 비활성 상태(replica_lag 음수)"
    condition_threshold {
      filter          = local.sql_replica_lag_filter
      comparison      = "COMPARISON_LT"
      threshold_value = 0
      duration        = "300s"
      aggregations {
        alignment_period   = "60s"
        per_series_aligner = "ALIGN_MIN"
      }
    }
  }
  alert_strategy { auto_close = "1800s" }
}
resource "google_monitoring_alert_policy" "sql_replica_missing" {
  count                 = local.sql_replica_alerts_enabled ? 1 : 0
  project               = var.project_id
  display_name          = "${var.name} SQL replica telemetry missing"
  combiner              = "OR"
  notification_channels = var.notification_channels
  documentation {
    content   = "복제 지연 메트릭이 10분간 없습니다. 부재 경보는 기존 수집 이력이 필요하므로 초기 메트릭 수집과 알림 전달을 따로 확인합니다. 데이터 부재는 지연 0을 의미하지 않습니다."
    mime_type = "text/markdown"
  }
  conditions {
    display_name = "replica_lag 메트릭 10분간 부재"
    condition_absent {
      filter   = local.sql_replica_lag_filter
      duration = "600s"
      aggregations {
        alignment_period   = "60s"
        per_series_aligner = "ALIGN_MAX"
      }
    }
  }
  alert_strategy { auto_close = "1800s" }
}
