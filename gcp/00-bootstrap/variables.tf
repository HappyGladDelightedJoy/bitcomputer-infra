variable "project_id" {
  type        = string
  description = "기존 GCP 프로젝트 ID."
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.project_id))
    error_message = "유효한 GCP 프로젝트 ID가 필요합니다."
  }
}
variable "region" {
  type    = string
  default = "asia-northeast3"
}
variable "state_bucket_name" {
  type    = string
  default = null
}
variable "tools_bucket_name" {
  type    = string
  default = null
}
variable "repository_names" {
  type    = object({ images = string, mirror = string, charts = string })
  default = { images = "emr-images", mirror = "emr-mirror", charts = "emr-charts" }
}

