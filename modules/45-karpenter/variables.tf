variable "name_prefix" {
  description = "리소스 이름에 사용할 <project>-<environment> 접두사"
  type        = string
  nullable    = false

  validation {
    condition     = trimspace(var.name_prefix) != ""
    error_message = "name_prefix는 빈 문자열일 수 없다."
  }
}

variable "common_tags" {
  description = "Root Module에서 전달하는 공통 AWS 태그"
  type        = map(string)
  nullable    = false
}

variable "cluster_name" {
  description = <<-EOT
    eksctl 이 만든 EKS 클러스터 이름.

    OIDC Provider 조회, IAM 정책의 kubernetes.io/cluster/<이름> 태그 조건,
    SQS 인터럽션 큐 이름(Karpenter 관례상 큐 이름 = 클러스터 이름)에 쓴다.
  EOT
  type        = string
  nullable    = false

  validation {
    condition     = trimspace(var.cluster_name) != ""
    error_message = "cluster_name은 빈 문자열일 수 없다."
  }
}

variable "enable_karpenter" {
  description = <<-EOT
    이 모듈 전체를 켤지 여부. 기본 false.

    클러스터가 아직 없는 1차 apply(10~40 계층)에서는 조회할 OIDC Provider 자체가
    없으므로 반드시 false여야 한다. eksctl로 클러스터를 만든 뒤 2차 apply에서
    true로 바꿔야 이 모듈의 모든 자원이 만들어진다.
  EOT
  type        = bool
  default     = false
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
