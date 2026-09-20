mock_provider "google" {}

variables {
  project_id        = "example-test"
  name              = "emr-validation"
  bastion_image     = "projects/unit-images/global/images/bastion-v1"
  operator_members  = ["user:operator@example.com"]
  tools_bucket_name = "example-tools"
  repository_names  = { images = "images", mirror = "mirror", charts = "charts" }
}

run "existing_primary_does_not_create_validation_replica" {
  command = plan
  assert {
    condition     = length(module.replication_validation) == 0 && output.replication_validation == null
    error_message = "Validation is optional and must not change an existing primary."
  }
}

run "replication_validation_requires_private_vpn" {
  command = plan
  variables {
    replication_validation_source            = { host = "10.0.21.7", username = "replica", ca_certificate = "test-ca" }
    replication_validation_password          = "TestPassword0000000"
    replication_validation_observer_password = "TestObserver0000000"
  }
  expect_failures = [var.replication_validation_source]
}
