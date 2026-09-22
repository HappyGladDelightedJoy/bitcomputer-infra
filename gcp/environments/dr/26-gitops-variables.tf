variable "gitops_enabled" {
  type    = bool
  default = false
}
variable "gitops_repository_enabled" {
  type        = bool
  default     = false
  description = "GitHub 설치 승인 완료 후 true로 설정합니다."
  validation {
    condition     = !var.gitops_repository_enabled || var.gitops_enabled
    error_message = "GitOps 저장소 연결에는 gitops_enabled=true가 필요합니다."
  }
}
variable "gitops_repository_url" {
  type    = string
  default = "https://github.com/HappyGladDelightedJoy/bitcomputer-gitops.git"
  validation {
    condition     = can(regex("^https://github[.]com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+[.]git$", var.gitops_repository_url))
    error_message = "인증 정보가 없는 GitHub HTTPS .git 주소를 사용하세요."
  }
}
variable "gitops_repository_name" {
  type    = string
  default = "bitcomputer-gitops"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,61}[a-z0-9]$", var.gitops_repository_name))
    error_message = "저장소 link 이름은 소문자/숫자/하이픈으로 지정하세요."
  }
}
variable "gitops_kubernetes_service_account" {
  type    = string
  default = "argocd/gitops-reader"
  validation {
    condition     = can(regex("^argocd/[a-z0-9-]+$", var.gitops_kubernetes_service_account))
    error_message = "GitOps 인증 KSA는 argocd namespace에 있어야 합니다."
  }
}
