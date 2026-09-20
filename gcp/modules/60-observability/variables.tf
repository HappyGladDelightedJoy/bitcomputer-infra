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
