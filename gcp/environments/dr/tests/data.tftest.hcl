mock_provider "google" {}

run "cloud_sql_is_private_and_protected" {
  command = plan
  module { source = "../../modules/30-sql" }
  variables {
    project_id     = "unit-test-project"
    name           = "emr-platform-dr"
    region         = "asia-northeast3"
    zone           = "asia-northeast3-a"
    network        = "projects/unit-test-project/global/networks/emr-platform-dr"
    psa_range_name = "emr-platform-dr-psa"
    enabled        = true
  }
  assert {
    condition = (
      !google_sql_database_instance.mysql[0].settings[0].ip_configuration[0].ipv4_enabled &&
      google_sql_database_instance.mysql[0].deletion_protection &&
      google_sql_database_instance.mysql[0].settings[0].backup_configuration[0].binary_log_enabled
    )
    error_message = "Cloud SQL은 private IP, 삭제 보호, 백업과 binlog를 사용해야 합니다."
  }
}

run "dms_destination_stays_empty" {
  command = plan
  module { source = "../../modules/30-sql" }
  variables {
    project_id      = "unit-test-project"
    name            = "emr-platform-dr"
    region          = "asia-northeast3"
    zone            = "asia-northeast3-a"
    network         = "projects/unit-test-project/global/networks/emr-platform-dr"
    psa_range_name  = "emr-platform-dr-psa"
    enabled         = true
    create_database = false
  }
  assert {
    condition     = length(google_sql_database.mysql) == 0
    error_message = "DMS 초기 적재 destination에는 사용자 DB를 미리 만들지 않아야 합니다."
  }
}
