variable "name" {
  type    = string
  default = "emr-platform-dr"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,20}[a-z0-9]$", var.name))
    error_message = "이름은 소문자/숫자/하이픈 4~22자로 입력하세요."
  }
}

variable "notification_channels" {
  type        = list(string)
  default     = []
  description = "이미 검증된 projects/.../notificationChannels/... 리소스 이름."
}

variable "project_id" {
  type        = string
  description = "bootstrap을 적용한 GCP 프로젝트 ID."
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.project_id))
    error_message = "유효한 프로젝트 ID가 필요합니다."
  }
}

variable "sql_enabled" {
  type    = bool
  default = false
}

variable "sql_role" {
  type    = string
  default = "primary"
  validation {
    condition     = contains(["primary", "replica"], var.sql_role) && (var.sql_role != "replica" || var.sql_enabled)
    error_message = "sql_role은 primary 또는 활성화된 replica여야 합니다."
  }
}

variable "sql_replica_lag_threshold_seconds" {
  type        = number
  default     = 60
  description = "복제 지연 경보 임계값(초). 측정된 RPO 보장값이 아닙니다."
  validation {
    condition     = var.sql_replica_lag_threshold_seconds > 0
    error_message = "복제 지연 임계값은 양수여야 합니다."
  }
}
