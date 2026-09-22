variable "bastion_name" {
  type = string
}

variable "enabled" {
  type    = bool
  default = false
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

variable "zone" {
  type    = string
  default = "asia-northeast3-a"
  validation {
    condition     = startswith(var.zone, "${var.region}-")
    error_message = "Bastion/Filestore zone은 선택한 region에 속해야 합니다."
  }
}

variable "region" {
  type    = string
  default = "asia-northeast3"
}
