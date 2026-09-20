mock_provider "google" {}

variables {
  project_id       = "unit-test-project"
  bastion_image    = "projects/unit-images/global/images/bastion-v1"
  operator_members = ["group:operators@example.invalid"]
}
run "private_foundation" {
  command = plan
  assert {
    condition     = google_compute_instance.bastion.network_interface[0].network_ip == "10.80.0.2"
    error_message = "Bastion IP는 교체해도 GKE MAN /32를 유지하는 예약 주소여야 합니다."
  }
  assert {
    condition     = toset(keys(output.handoff)) == toset(["schema_version", "project_id", "region", "cluster_name", "network", "subnetwork", "pod_range_name", "service_range_name", "master_ipv4_cidr_block", "node_service_account", "node_network_tag", "bastion", "artifact_registry", "sql", "redis", "filestore", "app_bucket", "secrets"]) && !issensitive(output.handoff)
    error_message = "handoff에는 허용된 비민감 필드만 포함해야 합니다."
  }
  assert {
    condition     = google_storage_bucket.app.versioning[0].enabled && google_storage_bucket.app.public_access_prevention == "enforced" && !google_storage_bucket.app.force_destroy && length(google_secret_manager_secret_iam_member.read) == 2
    error_message = "앱 파일 버전과 secret 단위 접근을 보존해야 합니다."
  }
  assert {
    condition     = alltrue([for grant in google_project_iam_member.bastion : !contains(["roles/owner", "roles/editor", "roles/secretmanager.admin", "roles/storage.admin"], grant.role)]) && google_service_account_iam_member.bastion_node_act_as.role == "roles/iam.serviceAccountUser"
    error_message = "Bastion은 node actAs만 위임받고 프로젝트 기본/데이터 관리자 권한을 가지면 안 됩니다."
  }
  assert {
    condition     = output.handoff.schema_version == 1 && output.handoff.node_network_tag == "emr-platform-dr-node"
    error_message = "클러스터 스크립트 handoff 계약이 깨졌습니다."
  }
  assert {
    condition     = output.handoff.sql == null && output.handoff.redis == null && output.handoff.filestore == null
    error_message = "선택 데이터 서비스는 명시적으로 켜기 전까지 null이어야 합니다."
  }
  assert {
    condition     = length(google_compute_instance.bastion.network_interface[0].access_config) == 0 && google_compute_instance.bastion.metadata["enable-oslogin"] == "TRUE"
    error_message = "Bastion은 공인 IP 없이 OS Login을 사용해야 합니다."
  }
  assert {
    condition     = length(google_service_account_iam_member.workload_identity) == 0
    error_message = "클러스터 생성 전에 Workload Identity 풀 바인딩을 만들 수 없습니다."
  }
}
run "immutable_image_required" {
  command = plan
  variables { bastion_image = "projects/example/global/images/family/debian-12" }
  expect_failures = [var.bastion_image]
}
run "post_cluster_identity" {
  command = plan
  variables { enable_workload_identity_bindings = true }
  assert {
    condition     = length(google_service_account_iam_member.workload_identity) == 2
    error_message = "클러스터 후 ESO와 앱 KSA 바인딩이 필요합니다."
  }
}
