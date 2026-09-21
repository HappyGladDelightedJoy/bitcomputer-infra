locals {
  # 기존 tfvars의 이름을 보존해 리소스 교체를 피합니다.
  name_prefix = var.name
  common_labels = {
    project     = var.project_name
    environment = "dr"
    managed_by  = "terraform"
    team        = var.team
  }
}
