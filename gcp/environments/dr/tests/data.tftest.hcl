mock_provider "google" {}
variables {
  project_id           = "unit-test-project"
  name                 = "test-dr"
  region               = "asia-northeast3"
  zone                 = "asia-northeast3-a"
  network              = "projects/unit-test-project/global/networks/test-dr-vpc"
  psa_range_name       = "test-dr-psa"
  client_cidrs         = ["10.80.0.0/20", "10.84.0.0/14"]
  filestore_admin_cidr = "10.80.0.2/32"
}
run "protected_primary" {
  command = plan
  module { source = "../../modules/30-data" }
  variables { sql_enabled = true }
  assert {
    condition     = google_sql_database_instance.mysql[0].deletion_protection && google_sql_database_instance.mysql[0].settings[0].deletion_protection_enabled
    error_message = "Cloud SQL은 Terraform과 API 양쪽 삭제 보호가 필요합니다."
  }
  assert {
    condition     = !google_sql_database_instance.mysql[0].settings[0].ip_configuration[0].ipv4_enabled && google_sql_database_instance.mysql[0].settings[0].backup_configuration[0].binary_log_enabled
    error_message = "Primary는 private IP와 binlog 백업이 필요합니다."
  }
  assert {
    condition     = output.sql.role == "primary" && length(google_sql_source_representation_instance.source) == 0
    error_message = "빈 기본 DB는 replica로 표시하면 안 됩니다."
  }
}
run "replica_requires_source" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    sql_enabled = true
    sql_role    = "replica"
  }
  expect_failures = [var.sql_role]
}
run "external_replica" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    sql_enabled = true
    sql_role    = "replica"
    external_source = {
      host             = "10.20.0.10"
      username         = "replicator"
      database_version = "MYSQL_8_0"
    }
    replication_password = "TEST-ONLY-NOT-A-REAL-PASSWORD"
  }
  assert {
    condition     = google_sql_database_instance.mysql[0].master_instance_name == "test-dr-external-source" && length(google_sql_database.mysql) == 0 && output.sql.role == "external_replica"
    error_message = "Replica는 native source 연결을 사용하고 복제 DB를 새로 만들지 않아야 합니다."
  }
}
run "promotion_keeps_source" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    sql_enabled = true
    sql_role    = "primary"
    external_source = {
      host             = "10.20.0.10"
      username         = "replicator"
      database_version = "MYSQL_8_0"
    }
    replication_password = "TEST-ONLY-NOT-A-REAL-PASSWORD"
  }
  assert {
    condition     = length(google_sql_source_representation_instance.source) == 1 && output.sql.role == "primary" && google_sql_database_instance.mysql[0].settings[0].backup_configuration[0].binary_log_enabled && length(google_sql_database.mysql) == 0
    error_message = "수동 승격 반영은 source 삭제나 DB 신규 생성 없이 처리해야 합니다."
  }
}
run "private_storage" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    redis_enabled     = true
    filestore_enabled = true
  }
  assert {
    condition     = anytrue([for rule in google_filestore_instance.shared[0].file_shares[0].nfs_export_options : rule.squash_mode == "NO_ROOT_SQUASH" && rule.ip_ranges == tolist(["10.80.0.2/32"])])
    error_message = "초기 파일 권한 설정을 위해 Bastion /32만 관리자 NFS 권한이 필요합니다."
  }
  assert {
    condition     = alltrue(flatten([for rule in google_filestore_instance.shared[0].file_shares[0].nfs_export_options : [for c in rule.ip_ranges : rule.squash_mode != "ROOT_SQUASH" || cidrhost("10.80.0.2/${split("/", c)[1]}", 0) != cidrhost(c, 0)]])) && toset(local.filestore_client_cidrs) == toset(["10.80.8.0/21", "10.80.4.0/22", "10.80.2.0/23", "10.80.1.0/24", "10.80.0.128/25", "10.80.0.64/26", "10.80.0.32/27", "10.80.0.16/28", "10.80.0.8/29", "10.80.0.4/30", "10.80.0.0/31", "10.80.0.3/32", "10.84.0.0/14"])
    error_message = "Basic Filestore의 앱 export는 Bastion /32와 겹치면 안 됩니다."
  }
  assert {
    condition     = google_redis_instance.cache[0].auth_enabled && google_redis_instance.cache[0].transit_encryption_mode == "SERVER_AUTHENTICATION"
    error_message = "Redis는 인증과 명시적 TLS 설정이 필요합니다."
  }
  assert {
    condition     = google_filestore_instance.shared[0].deletion_protection_enabled && google_filestore_instance.shared[0].networks[0].connect_mode == "PRIVATE_SERVICE_ACCESS"
    error_message = "Filestore는 private PSA와 삭제 보호가 필요합니다."
  }
}
