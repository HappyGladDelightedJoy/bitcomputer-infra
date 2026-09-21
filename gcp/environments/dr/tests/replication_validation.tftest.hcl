mock_provider "google" {}

variables {
  project_id       = "unit-test-project"
  bastion_image    = "projects/unit-images/global/images/bastion-v1"
  operator_members = ["group:operators@example.invalid"]
}

run "pilot_light_dms_is_opt_in" {
  command = plan
  assert {
    condition     = output.handoff.dms == null
    error_message = "DMS는 입력과 연결 준비 전 자동으로 생성되면 안 됩니다."
  }
}

run "running_requires_verified_connectivity" {
  command = plan
  variables { dms_desired_state = "RUNNING" }
  expect_failures = [var.dms_desired_state]
}
