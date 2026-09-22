mock_provider "google" {}
variables {
  project_id       = "unit-test-project"
  bastion_image    = "projects/unit-images/global/images/bastion-v1"
  operator_members = ["group:operators@example.invalid"]
}
run "regional_handoff" {
  command = plan
  variables {
    bastion_enabled   = true
    filestore_enabled = true
  }
  assert {
    condition     = output.service_handoff.filestore_location == "asia-northeast3" && output.service_handoff.filestore_zone == "asia-northeast3-a"
    error_message = "New location must coexist with the legacy zone field."
  }
}
run "legacy_handoff" {
  command = plan
  variables {
    bastion_enabled   = true
    filestore_enabled = true
    filestore_tier    = "BASIC_HDD"
  }
  assert {
    condition     = output.service_handoff.filestore_location == "asia-northeast3-a"
    error_message = "Basic handoff must remain zonal."
  }
}
run "root_capacity_rejected" {
  command = plan
  variables { filestore_capacity_gb = 1100 }
  expect_failures = [var.filestore_capacity_gb]
}
run "root_same_zone_rejected" {
  command = plan
  variables { secondary_zone = "asia-northeast3-a" }
  expect_failures = [var.secondary_zone]
}
