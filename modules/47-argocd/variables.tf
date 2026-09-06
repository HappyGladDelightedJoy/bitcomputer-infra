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

    Argo CD capability 가 만든 access entry 에 정책을 붙일 때(enable_cluster_access)
    와 gitops 가 cluster secret 에 적을 클러스터 ARN 출력에 쓴다.
  EOT
  type        = string
  nullable    = false

  validation {
    condition     = trimspace(var.cluster_name) != ""
    error_message = "cluster_name은 빈 문자열일 수 없다."
  }
}

variable "github_owner" {
  description = "CodeConnections 가 읽을 GitHub 조직/사용자 이름. gitops 레포의 owner"
  type        = string
  default     = "HappyGladDelightedJoy"
  nullable    = false
}

variable "gitops_repository" {
  description = "Argo CD 가 읽을 gitops 레포 이름. CodeConnections repoURL 을 만드는 데만 쓴다"
  type        = string
  default     = "bitcomputer-gitops"
  nullable    = false
}

variable "enable_cluster_access" {
  description = <<-EOT
    Argo CD capability 역할의 access entry 에 클러스터 정책을 붙일지 여부. 기본 false.

    access entry 자체는 `eksctl create capability` 가 만든다(테라폼이 만들지
    않는다). 그래서 capability 가 ACTIVE 가 되기 전에는 붙일 대상이 없어 이
    값이 false 여야 한다. capability 생성 뒤 true 로 바꿔 apply 한다.
  EOT
  type        = bool
  default     = false
  nullable    = false
}
