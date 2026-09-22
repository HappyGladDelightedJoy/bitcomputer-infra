mock_provider "google" {}
variables {
  project_id       = "unit-test-project"
  bastion_image    = "projects/unit-images/global/images/bastion-v1"
  operator_members = ["group:operators@example.invalid"]
}
run "edge_off_by_default" {
  command = plan
  assert {
    condition     = module.platform.edge == null
    error_message = "도메인이 없는 기반 apply에서 LB 진입점 리소스를 만들면 안 됩니다."
  }
}
run "service_edge" {
  command = plan
  variables {
    bastion_enabled                   = true
    edge_enabled                      = true
    service_domain                    = "emr.example.com"
    sql_enabled                       = true
    redis_enabled                     = true
    filestore_enabled                 = true
    enable_workload_identity_bindings = true
  }
  assert {
    condition     = module.platform.edge.address_name == "emr-platform-dr-https" && output.service_handoff.domain == "emr.example.com"
    error_message = "Gateway와 Terraform IP/cert 계약이 일치해야 합니다."
  }
  assert {
    condition     = module.security.sql_proxy_role == "roles/cloudsql.client" && output.service_handoff.workload_identity_enabled
    error_message = "SQL Auth Proxy에 WI와 Cloud SQL Client 권한이 필요합니다."
  }
  assert {
    condition     = contains(var.gateway_backend_ports, "3000") && output.service_handoff.filestore_instance == "emr-platform-dr-files"
    error_message = "프론트 health check 포트 또는 Filestore ID가 누락됐습니다."
  }
}

run "certificate_before_activation" {
  command = plan
  variables {
    certificate_enabled = true
    service_domain      = "emr.example.com"
  }
  assert {
    condition     = module.platform.edge == null && module.platform.bastion == null
    error_message = "인증서 준비로 Bastion·IP·Cloud Armor를 생성하지 않습니다."
  }
  assert {
    condition     = output.certificate_handoff.name == "emr-platform-dr-https"
    error_message = "사전 인증서는 activation에서 같은 주소로 유지되어야 합니다."
  }
}
