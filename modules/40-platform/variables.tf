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

variable "private_app_subnet_id" {
  description = "Bastion을 둘 Private App Subnet ID. AZ a 하나만 쓴다 - Bastion은 이중화 대상이 아니다"
  type        = string
  nullable    = false
}

variable "bastion_sg_id" {
  description = "20-security 모듈이 만든 Bastion Security Group ID"
  type        = string
  nullable    = false
}

variable "bastion_instance_profile_name" {
  description = "20-security 모듈이 만든 Bastion IAM 인스턴스 프로파일 이름"
  type        = string
  nullable    = false
}

variable "cluster_name" {
  description = "EKS 클러스터 이름. Bastion user_data의 update-kubeconfig 안내 문구에 쓴다"
  type        = string
  nullable    = false
}

variable "enable_cloudfront" {
  description = <<-EOT
    CloudFront 배포를 만들지 여부. 기본 false.

    CloudFront VPC Origin이 가리킬 Internal ALB는 Gateway API 컨트롤러가
    클러스터에서 만든다. 클러스터도 ALB도 없는 1차 apply 단계에서는 false로
    두고, ALB가 생긴 뒤 alb_arn과 함께 true로 바꾼다.
  EOT
  type        = bool
  default     = false
  nullable    = false
}

variable "alb_arn" {
  description = "CloudFront VPC Origin이 가리킬 Internal ALB ARN. enable_cloudfront=true면 필수"
  type        = string
  default     = ""
  nullable    = false

  validation {
    condition     = !var.enable_cloudfront || trimspace(var.alb_arn) != ""
    error_message = "enable_cloudfront = true면 alb_arn을 반드시 채워야 한다."
  }
}

variable "waf_web_acl_arn" {
  description = "CloudFront에 붙일 WAF WebACL ARN (스코프 CLOUDFRONT, us-east-1). 20-security 모듈 출력"
  type        = string
  nullable    = false
}

variable "acm_certificate_arn" {
  description = "CloudFront 뷰어 인증서 ARN (us-east-1). null이면 CloudFront 기본 인증서(*.cloudfront.net)를 쓴다"
  type        = string
  default     = null
  nullable    = true
}

variable "domain_name" {
  description = "CloudFront에 연결할 커스텀 도메인. 비어 있으면 별칭(CNAME)을 등록하지 않는다"
  type        = string
  default     = ""
  nullable    = false
}

variable "bastion_role_arn" {
  description = "20-security 가 만든 Bastion IAM 역할 ARN. EKS access entry 의 principal"
  type        = string
  nullable    = false
}

variable "enable_bastion_cluster_access" {
  description = <<-EOT
    Bastion 역할에 EKS access entry(ClusterAdmin)를 붙일지 여부. 기본 false.

    클러스터가 있어야 만들 수 있으므로 eksctl create cluster 뒤 2차 apply 에서
    enable_karpenter 와 함께 true 로 바꾼다. 이게 없으면 Bastion 의 kubectl 이
    Unauthorized 다.
  EOT
  type        = bool
  default     = false
  nullable    = false
}
