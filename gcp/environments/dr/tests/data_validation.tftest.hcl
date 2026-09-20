mock_provider "google" {}
run "public_source_rejected" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    sql_enabled          = true
    external_source      = { host = "203.0.113.10", username = "replicator", database_version = "MYSQL_8_4" }
    replication_password = "TEST-ONLY-REPLICATION-SECRET"
  }
  expect_failures = [var.external_source]
}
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
run "ssd_capacity_rejected" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    filestore_enabled     = true
    filestore_tier        = "BASIC_SSD"
    filestore_capacity_gb = 1024
  }
  expect_failures = [var.filestore_capacity_gb]
}
run "replication_secret_required" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    sql_enabled     = true
    sql_role        = "replica"
    external_source = { host = "10.20.0.10", username = "replicator", database_version = "MYSQL_8_4" }
  }
  expect_failures = [var.replication_password]
}
run "unsupported_source_rejected" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    sql_enabled          = true
    sql_role             = "replica"
    external_source      = { host = "10.20.0.10", username = "replicator", database_version = "MYSQL_9_7" }
    replication_password = "TEST-ONLY-REPLICATION-SECRET"
  }
  expect_failures = [var.external_source]
}
run "redis_tls_opt_out_is_explicit" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    redis_enabled     = true
    redis_tls_enabled = false
  }
  assert {
    condition     = google_redis_instance.cache[0].auth_enabled && google_redis_instance.cache[0].transit_encryption_mode == "DISABLED"
    error_message = "TLS opt-out도 AUTH를 비활성화하면 안 됩니다."
  }
}
run "source_password_exceeding_cloud_sql_limit_is_rejected" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    sql_enabled          = true
    sql_role             = "replica"
    external_source      = { host = "10.20.0.10", username = "replicator", database_version = "MYSQL_8_4" }
    replication_password = "123456789012345678901234567890123"
  }
  expect_failures = [var.replication_password]
}
