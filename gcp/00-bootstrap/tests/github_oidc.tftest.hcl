mock_provider "google" {}

variables { project_id = "unit-test-project" }

run "no_publish_identity_by_default" {
  command = plan
  assert {
    condition     = output.github_publish == {}
    error_message = "기존 bootstrap에 CI 권한을 자동 추가하면 안 됩니다."
  }
}

run "publish_is_main_and_workflow_scoped" {
  command = plan
  variables {
    github_ci_enabled = true
    github_owner_id   = "123456"
    github_repositories = {
      emr    = { name = "example/bitcomputer-emr", id = "123457" }
      gitops = { name = "example/bitcomputer-gitops", id = "123458" }
    }
  }
  assert {
    condition = alltrue([for p in google_iam_workload_identity_pool_provider.github :
      strcontains(p.attribute_condition, "assertion.ref == 'refs/heads/main'") &&
      strcontains(p.attribute_condition, "assertion.repository_owner_id == '123456'") &&
      strcontains(p.attribute_condition, ".github/workflows/gcp-artifacts.yml@refs/heads/main") &&
      strcontains(p.attribute_condition, "assertion.environment == 'gcp-dr'")
    ])
    error_message = "발행 OIDC는 immutable repo/owner ID, main, workflow, environment를 제한해야 합니다."
  }
  assert {
    condition     = toset([for v in google_artifact_registry_repository_iam_member.github : v.repository]) == toset(["emr-images", "emr-charts", "emr-mirror"]) && alltrue([for v in google_artifact_registry_repository_iam_member.github : v.role == "roles/artifactregistry.writer"])
    error_message = "CI는 Registry 게시 권한만 가져야 합니다."
  }
}

run "enabled_requires_immutable_ids" {
  command = plan
  variables { github_ci_enabled = true }
  expect_failures = [var.github_ci_enabled]
}
