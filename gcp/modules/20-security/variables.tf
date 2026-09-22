variable "app_kubernetes_service_account" {
  type    = string
  default = "bitcomputer/bitcomputer"
  validation {
    condition     = can(regex("^[a-z0-9-]+/[a-z0-9-]+$", var.app_kubernetes_service_account))
    error_message = "KSA는 namespace/service-account 형식이어야 합니다."
  }
}

variable "enable_workload_identity_bindings" {
  type        = bool
  default     = false
  description = "GKE workload pool 생성 확인 후에만 true로 바꿉니다."
}

variable "eso_kubernetes_service_account" {
  type    = string
  default = "external-secrets/external-secrets"
  validation {
    condition     = can(regex("^[a-z0-9-]+/[a-z0-9-]+$", var.eso_kubernetes_service_account))
    error_message = "KSA는 namespace/service-account 형식이어야 합니다."
  }
}

variable "name" {
  type    = string
  default = "emr-platform-dr"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,20}[a-z0-9]$", var.name))
    error_message = "이름은 소문자/숫자/하이픈 4~22자로 입력하세요."
  }
}

variable "operator_members" {
  type        = set(string)
  description = "IAP/OS Login 운영자 IAM user 또는 group."
  validation {
    condition     = length(var.operator_members) > 0 && alltrue([for m in var.operator_members : can(regex("^(user|group):[^@ ]+@[^@ ]+$", m))])
    error_message = "최소 하나의 명시적 user:/group: 운영자를 지정하세요."
  }
}

variable "project_id" {
  type        = string
  description = "bootstrap을 적용한 GCP 프로젝트 ID."
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.project_id))
    error_message = "유효한 프로젝트 ID가 필요합니다."
  }
}

variable "region" {
  type    = string
  default = "asia-northeast3"
}

variable "repository_names" {
  type    = object({ images = string, mirror = string, charts = string })
  default = { images = "emr-images", mirror = "emr-mirror", charts = "emr-charts" }
}

variable "tools_bucket_name" {
  type    = string
  default = null
}

variable "sql_enabled" {
  type    = bool
  default = false
}
variable "bastion_iam_profile" {
  type        = string
  default     = "create"
  description = "create preserves bootstrap container.admin; operations removes cluster create/delete and requires existing Kubernetes RBAC."
  validation {
    condition     = contains(["create", "operations"], var.bastion_iam_profile)
    error_message = "bastion_iam_profile must be create or operations."
  }
}
