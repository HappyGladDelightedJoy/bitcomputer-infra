mock_provider "google" {
  mock_data "google_project" {
    defaults = { number = "269350746777" }
  }
}

variables {
  project_id       = "unit-test-project"
  bastion_image    = "projects/unit-images/global/images/bastion-v1"
  operator_members = ["group:operators@example.invalid"]
}

run "gitops_off_keeps_existing_foundation" {
  command = plan
  assert {
    condition     = output.gitops_handoff == null
    error_message = "GitOps를 켜지 않은 기존 환경은 연결이나 IAM을 추가하면 안 됩니다."
  }
}

run "connection_before_github_approval" {
  command = plan
  variables { gitops_enabled = true }
  assert {
    condition     = output.gitops_handoff.repository_enabled == false && module.gitops.repository_count == 0 && module.gitops.workload_identity_count == 0
    error_message = "GitHub 승인/클러스터 생성 전에는 repo link와 WI 바인딩을 만들면 안 됩니다."
  }
}

run "private_read_only_gitops" {
  command = plan
  variables {
    bastion_enabled                   = true
    gitops_enabled                    = true
    gitops_repository_enabled         = true
    enable_workload_identity_bindings = true
  }
  assert {
    condition     = output.gitops_handoff.proxy_url == "https://asia-northeast3-git.developerconnect.dev/269350746777/emr-platform-dr-github/bitcomputer-gitops"
    error_message = "Git proxy URI에는 project ID가 아닌 Google이 조회한 project number가 필요합니다."
  }
  assert {
    condition     = module.gitops.git_role == "roles/developerconnect.gitProxyReader" && module.gitops.git_condition == null
    error_message = "Git proxy는 프로젝트의 읽기 전용 역할을 사용하며 지원하지 않는 resource 조건으로 차단하면 안 됩니다."
  }
  assert {
    condition     = module.gitops.registry_names == toset(["emr-charts"]) && module.gitops.workload_identity_count == 1
    error_message = "Argo 인증 계정은 charts 읽기와 전용 KSA 연결만 필요합니다."
  }
  assert {
    condition     = contains(module.network.private_dns_domains, "developerconnect.dev")
    error_message = "Git proxy DNS도 Private Google Access로 해석해야 합니다."
  }
}

run "link_requires_connection" {
  command = plan
  variables { gitops_repository_enabled = true }
  expect_failures = [var.gitops_repository_enabled]
}
