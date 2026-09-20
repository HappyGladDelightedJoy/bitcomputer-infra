mock_provider "google" {}

variables {
  project_id = "unit-test-project"
}

run "bootstrap_contract" {
  command = plan
  assert {
    condition     = output.artifact_registry != null
    error_message = "사설 배포에 필요한 세 Artifact Registry 저장소를 제공해야 합니다."
  }
}
