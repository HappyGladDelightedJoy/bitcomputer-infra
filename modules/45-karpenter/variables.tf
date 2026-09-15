variable "name_prefix" {
  description = "Karpenter 지원 리소스 이름에 사용할 <project>-<environment> 접두사"
  type        = string
  nullable    = false

  validation {
    condition     = trimspace(var.name_prefix) != ""
    error_message = "name_prefix는 빈 문자열일 수 없다."
  }
}

variable "cluster_name" {
  description = "eksctl로 생성한 EKS Cluster 이름"
  type        = string
  nullable    = false

  validation {
    condition = (
      length(var.cluster_name) >= 1 &&
      length(var.cluster_name) <= 80 &&
      can(regex("^[0-9A-Za-z_-]*$", var.cluster_name))
    )
    error_message = "cluster_name은 SQS Queue 이름으로 사용할 수 있는 유효한 EKS Cluster 이름이어야 한다."
  }
}

variable "enable_karpenter" {
  description = "EKS Cluster 생성 후 Karpenter 지원 리소스를 생성할지 여부"
  type        = bool
  default     = false
  nullable    = false
}

variable "common_tags" {
  description = "Root Module에서 전달하는 공통 AWS 태그"
  type        = map(string)
  nullable    = false
}

variable "enable_cloudwatch_observability" {
  description = <<-EOT
    Container Insights 를 켤 때 true. Karpenter 노드 역할에 CloudWatchAgentServerPolicy
    를 붙인다(에이전트 DaemonSet 이 노드 역할로 메트릭·로그를 쓴다). 기본 false.
  EOT
  type        = bool
  default     = false
  nullable    = false
}

variable "enable_session_logging" {
  description = <<-EOT
    40-platform 의 Session Manager 세션 로그를 켤 때 true. 기본 설정 문서가 계정·리전
    공용이라 노드로 여는 세션도 스트리밍 대상인데, 쓰기 권한이 없으면 SSM Agent 가 경고만
    남기고 기록 없이 세션을 연다. 그래서 노드 역할에도 같은 쓰기 권한을 붙인다. 기본 false.
  EOT
  type        = bool
  default     = false
  nullable    = false
}

variable "session_log_group_arn" {
  description = "노드 역할이 쓸 40-platform 세션 로그 그룹 ARN. 세션 로그를 켜면 필수"
  type        = string
  default     = ""
  nullable    = false

  validation {
    condition     = !var.enable_session_logging || trimspace(var.session_log_group_arn) != ""
    error_message = "세션 로그를 켜려면 session_log_group_arn이 필요하다."
  }
}
