mock_provider "google" {}
variables { project_id = "unit-test-project" }
run "state_and_artifact_protection" {
  command = plan
  assert {
    condition     = google_storage_bucket.state.versioning[0].enabled && !google_storage_bucket.state.force_destroy && google_storage_bucket.state.public_access_prevention == "enforced" && google_storage_bucket.state.uniform_bucket_level_access
    error_message = "State는 비공개 버전 보존이 필요하며 일괄 삭제를 허용할 수 없습니다."
  }
  assert {
    condition     = google_storage_bucket.tools.public_access_prevention == "enforced" && google_storage_bucket.tools.uniform_bucket_level_access
    error_message = "도구 버킷은 비공개여야 합니다."
  }
  assert {
    condition     = length(google_artifact_registry_repository.docker) == 3 && alltrue([for r in google_artifact_registry_repository.docker : r.format == "DOCKER" && r.docker_config[0].immutable_tags && length(r.cleanup_policies) == 0])
    error_message = "세 Docker 저장소에 immutable tag를 적용하고 자동 삭제를 금지해야 합니다."
  }
  assert {
    condition     = length(google_project_service.required) == 21 && alltrue([for api in ["certificatemanager.googleapis.com", "datamigration.googleapis.com", "developerconnect.googleapis.com", "sts.googleapis.com"] : contains(keys(google_project_service.required), api)]) && alltrue([for s in google_project_service.required : !s.disable_on_destroy])
    error_message = "필수 API는 destroy 시 비활성화하면 안 됩니다."
  }
}
