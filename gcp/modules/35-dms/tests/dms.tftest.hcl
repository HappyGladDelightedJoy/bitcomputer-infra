mock_provider "google" {}

variables {
  project_id                = "unit-test-project"
  name                      = "emr-platform-dr"
  region                    = "asia-northeast3"
  network                   = "projects/unit-test-project/global/networks/emr-platform-dr"
  enabled                   = true
  source_database           = { host = "10.20.0.10", username = "emr_gcp_dms", ca_certificate = "-----BEGIN CERTIFICATE-----\nTEST\n-----END CERTIFICATE-----" }
  source_password           = "TEST-ONLY-PASSWORD"
  destination_instance_name = "emr-platform-dr-mysql"
  databases                 = ["bitcomputer"]
}

run "continuous_job_is_safe_before_readiness" {
  command = plan
  assert {
    condition = (
      google_database_migration_service_migration_job.continuous[0].type == "CONTINUOUS" &&
      google_database_migration_service_migration_job.continuous[0].desired_state == "NOT_STARTED" &&
      google_database_migration_service_migration_job.continuous[0].deletion_policy == "PREVENT"
    )
    error_message = "DMS job은 continuous/prevent이며 readiness 전 시작하지 않아야 합니다."
  }
  assert {
    condition     = google_database_migration_service_migration_job.continuous[0].vpc_peering_connectivity[0].vpc == var.network
    error_message = "DMS는 공개 IP가 아니라 VPN 경로가 연결된 DR VPC를 사용해야 합니다."
  }
}

run "running_requires_explicit_input" {
  command = plan
  variables { desired_state = "RUNNING" }
  assert {
    condition     = google_database_migration_service_migration_job.continuous[0].desired_state == "RUNNING"
    error_message = "준비 확인 뒤에는 명시적으로 RUNNING 전환할 수 있어야 합니다."
  }
}
