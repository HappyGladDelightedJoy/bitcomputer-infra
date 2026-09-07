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
