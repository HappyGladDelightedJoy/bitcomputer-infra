mock_provider "google" {}

run "dms_rejects_public_source" {
  command = plan
  module { source = "../../modules/35-dms" }
  variables {
    project_id                = "unit-test-project"
    name                      = "emr-platform-dr"
    region                    = "asia-northeast3"
    network                   = "projects/unit-test-project/global/networks/emr-platform-dr"
    enabled                   = true
    source_database           = { host = "203.0.113.10", username = "emr_gcp_dms", ca_certificate = "-----BEGIN CERTIFICATE-----\nTEST\n-----END CERTIFICATE-----" }
    source_password           = "TEST-ONLY-PASSWORD"
    destination_instance_name = "emr-platform-dr-mysql"
  }
  expect_failures = [var.source_database]
}

run "dms_requires_long_password" {
  command = plan
  module { source = "../../modules/35-dms" }
  variables {
    project_id                = "unit-test-project"
    name                      = "emr-platform-dr"
    region                    = "asia-northeast3"
    network                   = "projects/unit-test-project/global/networks/emr-platform-dr"
    enabled                   = true
    source_database           = { host = "10.20.0.10", username = "emr_gcp_dms", ca_certificate = "-----BEGIN CERTIFICATE-----\nTEST\n-----END CERTIFICATE-----" }
    source_password           = "too-short"
    destination_instance_name = "emr-platform-dr-mysql"
  }
  expect_failures = [var.source_password]
}

run "dms_rejects_unpaired_client_identity" {
  command = plan
  module { source = "../../modules/35-dms" }
  variables {
    project_id                = "unit-test-project"
    name                      = "emr-platform-dr"
    region                    = "asia-northeast3"
    network                   = "projects/unit-test-project/global/networks/emr-platform-dr"
    enabled                   = true
    source_database           = { host = "10.20.0.10", username = "emr_gcp_dms", ca_certificate = "-----BEGIN CERTIFICATE-----\nTEST\n-----END CERTIFICATE-----" }
    source_password           = "TEST-ONLY-PASSWORD"
    source_client_certificate = "-----BEGIN CERTIFICATE-----\nTEST\n-----END CERTIFICATE-----"
    destination_instance_name = "emr-platform-dr-mysql"
  }
  expect_failures = [var.source_client_certificate]
}
