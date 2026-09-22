variable "app_cidr" {
  type    = string
  default = "10.80.0.0/20"
}

variable "bastion_enabled" {
  type        = bool
  default     = false
  description = "DR activation에서만 private Bastion을 생성합니다."
}

variable "edge_enabled" {
  type        = bool
  default     = false
  description = "DR activation에서만 HTTPS edge 기반을 생성합니다."
}

variable "certificate_enabled" {
  type    = bool
  default = false
}

variable "bastion_image" {
  type        = string
  description = "검증된 도구가 설치된 immutable custom image self-link; family는 금지합니다."
  validation {
    condition     = can(regex("^(https://www.googleapis.com/compute/v1/)?projects/[a-z][a-z0-9-]+/global/images/[a-z][a-z0-9-]*$", var.bastion_image))
    error_message = "Bastion은 image family가 아닌 고정 custom image self-link가 필요합니다."
  }
}

variable "bastion_machine_type" {
  type    = string
  default = "e2-small"
}

variable "bastion_network_tag" {
  type = string
}

variable "bastion_service_account" {
  type = string
}

variable "name" {
  type    = string
  default = "emr-platform-dr"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,20}[a-z0-9]$", var.name))
    error_message = "이름은 소문자/숫자/하이픈 4~22자로 입력하세요."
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

variable "subnetwork" {
  type = string
}

variable "zone" {
  type    = string
  default = "asia-northeast3-a"
  validation {
    condition     = startswith(var.zone, "${var.region}-")
    error_message = "Bastion/Filestore zone은 선택한 region에 속해야 합니다."
  }
}

variable "service_domain" {
  type    = string
  default = null
}
variable "waf_preview" {
  type        = bool
  default     = true
  description = "Preview SQLi/XSS matches first; false enforces deny(403)."
}
variable "waf_sensitivity" {
  type    = number
  default = 1
  validation {
    condition     = contains([1, 2, 3, 4], var.waf_sensitivity)
    error_message = "waf_sensitivity must be 1, 2, 3 or 4."
  }
}
