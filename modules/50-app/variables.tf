variable "name_prefix" {
  description = "AWS 역할 이름의 접두사."
  type        = string
}

variable "common_tags" {
  description = "루트의 공통 태그."
  type        = map(string)
}

variable "cluster_name" {
  description = "eksctl이 생성하는 EKS 클러스터 이름."
  type        = string
}

variable "xray_bucket_arn" {
  description = "30-data의 X-ray 버킷 ARN."
  type        = string
}

variable "enable_app_s3_access" {
  description = "EKS와 OIDC Provider 생성 뒤 true. 기본값은 역할/클러스터 조회를 생성하지 않는다."
  type        = bool
  default     = false
}

variable "workload_s3_access" {
  description = "명시한 ServiceAccount별 X-ray 버킷 읽기/쓰기 경로. Kubernetes SA는 GitOps가 생성한다."
  type = map(object({
    namespace       = string
    service_account = string
    read_prefixes   = optional(set(string), [])
    write_prefixes  = optional(set(string), [])
  }))
  default = {}
  validation {
    condition = alltrue([
      for key, access in var.workload_s3_access :
      can(regex("^[a-z0-9][a-z0-9-]{0,23}$", key)) &&
      can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", access.namespace)) &&
      can(regex("^[a-z0-9]([-a-z0-9.]*[a-z0-9])?$", access.service_account)) &&
      length(setunion(access.read_prefixes, access.write_prefixes)) > 0 &&
      alltrue([for prefix in setunion(access.read_prefixes, access.write_prefixes) :
        endswith(prefix, "/") && !startswith(prefix, "/") &&
        !can(regex("[*?]", prefix)) && trimspace(prefix) == prefix
      ])
    ])
    error_message = "이름과 SA/namespace를 정확히 지정하고, prefix는 /로 끝나는 비어 있지 않은 상대 경로여야 한다. 와일드카드는 허용하지 않는다."
  }
}
