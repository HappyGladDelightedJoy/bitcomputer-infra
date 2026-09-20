mock_provider "google" {}

variables {
  project_id       = "unit-test-project"
  bastion_image    = "projects/unit-images/global/images/bastion-v1"
  operator_members = ["group:operators@example.invalid"]
}
run "private_foundation" {
  command = plan
  assert {
    condition     = module.platform.bastion.private_ip == "10.80.0.2"
    error_message = "Bastion IP는 교체해도 GKE MAN /32를 유지하는 예약 주소여야 합니다."
  }
  assert {
    condition     = toset(keys(output.handoff)) == toset(["schema_version", "project_id", "region", "cluster_name", "network", "subnetwork", "pod_range_name", "service_range_name", "master_ipv4_cidr_block", "node_service_account", "node_network_tag", "bastion", "artifact_registry", "sql", "redis", "filestore", "app_bucket", "secrets"]) && !issensitive(output.handoff)
    error_message = "handoff에는 허용된 비민감 필드만 포함해야 합니다."
  }
  assert {
    condition     = module.app.bucket_protection.versioning && module.app.bucket_protection.public_access_prevention == "enforced" && !module.app.bucket_protection.force_destroy && module.app.secret_reader_count == 2
    error_message = "앱 파일 버전과 secret 단위 접근을 보존해야 합니다."
  }
  assert {
    condition     = alltrue([for role in module.security.bastion_roles : !contains(["roles/owner", "roles/editor", "roles/secretmanager.admin", "roles/storage.admin"], role)]) && module.security.node_act_as_role == "roles/iam.serviceAccountUser"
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
    condition     = module.platform.bastion_public_ip_count == 0 && module.platform.bastion_oslogin_enabled
    error_message = "Bastion은 공인 IP 없이 OS Login을 사용해야 합니다."
  }
  assert {
    condition     = module.security.workload_identity_binding_count == 0
    error_message = "클러스터 생성 전에 Workload Identity 풀 바인딩을 만들 수 없습니다."
  }
}
run "scoped_operator_access" {
  command = plan
  assert {
    condition     = alltrue([for grant in values(module.bastion_access.operator_access.oslogin) : grant.instance == "emr-platform-dr-bastion" && grant.role == "roles/compute.osAdminLogin"]) && length(module.bastion_access.operator_access.oslogin) == 1
    error_message = "OS Login must remain scoped to the Bastion instance and explicit operator."
  }
  assert {
    condition     = alltrue([for grant in values(module.bastion_access.operator_access.iap) : grant.instance == "emr-platform-dr-bastion" && grant.role == "roles/iap.tunnelResourceAccessor" && grant.condition == "destination.port == 22"]) && length(module.bastion_access.operator_access.iap) == 1
    error_message = "IAP must remain instance-scoped and SSH-only."
  }
  assert {
    condition     = module.observability.sql_cpu_alert_count == 0
    error_message = "Disabled SQL must not create CPU alerts."
  }
}
run "enabled_data_wiring" {
  command = plan
  variables {
    sql_enabled       = true
    redis_enabled     = true
    filestore_enabled = true
  }
  assert {
    condition     = output.handoff.sql != null && output.handoff.redis != null && output.handoff.filestore != null && module.observability.sql_cpu_alert_count == 1
    error_message = "Root module wiring must expose enabled data services and one SQL CPU alert."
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
    condition     = module.security.workload_identity_binding_count == 2
    error_message = "클러스터 후 ESO와 앱 KSA 바인딩이 필요합니다."
  }
}
