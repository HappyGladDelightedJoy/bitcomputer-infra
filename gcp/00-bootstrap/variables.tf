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
variable "project_name" {
  type        = string
  default     = "emr-platform"
  description = "AWS와 공유하는 리소스 이름 prefix. GCP SA 길이를 위해 16자 이하로 제한합니다."
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,14}[a-z0-9]$", var.project_name))
    error_message = "project_name은 3~16자의 소문자·숫자·하이픈 이름이어야 합니다."
  }
}
variable "bastion_image_build_subnet_cidr" {
  type        = string
  default     = "10.250.0.0/26"
  description = "DR 운영 VPC와 겹치지 않는 전용 이미지 빌드 subnet."
  validation {
    condition = can(cidrhost(var.bastion_image_build_subnet_cidr, 1)) && can(regex(
      "^(10\\.|192\\.168\\.|172\\.(1[6-9]|2[0-9]|3[01])\\.).*/(2[4-9]|3[0-2])$",
      var.bastion_image_build_subnet_cidr,
    ))
    error_message = "빌드 subnet은 /24~/32 범위의 RFC1918 IPv4 CIDR이어야 합니다."
  }
}
variable "bastion_image_build_zone" {
  type        = string
  default     = null
  nullable    = true
  description = "Packer 임시 VM zone. null이면 region-a를 사용합니다."
  validation {
    condition     = var.bastion_image_build_zone == null || startswith(var.bastion_image_build_zone, "${var.region}-")
    error_message = "빌드 zone은 bootstrap region에 속해야 합니다."
  }
}
variable "bastion_image_build_operators" {
  type        = set(string)
  default     = []
  description = "빌드 SA를 단기 가장할 운영자 user/group/serviceAccount principal."
  validation {
    condition = alltrue([
      for member in var.bastion_image_build_operators :
      can(regex("^(user|group|serviceAccount):[^@ ]+@[^@ ]+$", member))
    ])
    error_message = "빌드 운영자는 user:, group: 또는 serviceAccount: principal이어야 합니다."
  }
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
