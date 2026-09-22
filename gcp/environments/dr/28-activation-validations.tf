check "activation_dependencies" {
  assert {
    condition     = !var.filestore_enabled || var.bastion_enabled
    error_message = "filestore_enabled=true에는 관리자 경로용 bastion_enabled=true가 필요합니다."
  }
  assert {
    condition     = !var.enable_workload_identity_bindings || var.bastion_enabled
    error_message = "Workload Identity 연결은 Bastion에서 GKE를 만든 뒤 활성화합니다."
  }
}
