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
variable "github_ci_enabled" {
  type    = bool
  default = false
  validation {
    condition = !var.github_ci_enabled || (
      can(regex("^[0-9]+$", var.github_owner_id)) &&
      toset(keys(var.github_repositories)) == toset(["emr", "gitops"])
    )
    error_message = "CI를 켜려면 조직 ID와 emr/gitops 저장소 이름·ID가 필요합니다."
  }
}
variable "github_owner_id" {
  type    = string
  default = null
}
variable "github_repositories" {
  type    = map(object({ name = string, id = string }))
  default = {}
  validation {
    condition = alltrue([for k, v in var.github_repositories :
      contains(["emr", "gitops"], k) && can(regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", v.name)) && can(regex("^[0-9]+$", v.id))
    ])
    error_message = "emr/gitops 키에 owner/repo 이름과 숫자 repository ID를 지정하세요."
  }
}
