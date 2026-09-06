variable "name_prefix" {
  description = "Platform 리소스 이름에 사용할 <project>-<environment> 접두사"
  type        = string
  nullable    = false

  validation {
    condition     = trimspace(var.name_prefix) != ""
    error_message = "name_prefix는 빈 문자열일 수 없다."
  }
}

variable "bastion_subnet_id" {
  description = "Bastion을 배치할 첫 번째 Private App Subnet ID"
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^subnet-[0-9a-f]+$", var.bastion_subnet_id))
    error_message = "bastion_subnet_id는 올바른 Subnet ID 형식이어야 한다."
  }
}

variable "bastion_security_group_id" {
  description = "20-security 모듈에서 생성한 Bastion Security Group ID"
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^sg-[0-9a-f]+$", var.bastion_security_group_id))
    error_message = "bastion_security_group_id는 올바른 Security Group ID 형식이어야 한다."
  }
}

variable "bastion_instance_profile_name" {
  description = "20-security 모듈에서 생성한 Bastion IAM Instance Profile 이름"
  type        = string
  nullable    = false

  validation {
    condition     = trimspace(var.bastion_instance_profile_name) != ""
    error_message = "bastion_instance_profile_name은 빈 문자열일 수 없다."
  }
}

variable "common_tags" {
  description = "Root Module에서 전달하는 공통 AWS 태그"
  type        = map(string)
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

variable "bastion_tools_bundle" {
  description = "업로드한 Linux x86_64 tar.gz의 S3 key와 SHA-256. null이면 자동 설치하지 않는다."
  type        = object({ key = string, sha256 = string })
  default     = null
  validation {
    condition = var.bastion_tools_bundle == null ? true : (
      can(regex("^bastion/[a-zA-Z0-9._/-]+\\.tar\\.gz$", var.bastion_tools_bundle.key)) &&
      !strcontains(var.bastion_tools_bundle.key, "..") &&
      can(regex("^[a-f0-9]{64}$", var.bastion_tools_bundle.sha256))
    )
    error_message = "bastion/ 아래의 tar.gz key와 소문자 64자리 SHA-256을 입력한다."
  }
}

variable "enable_access_logs" {
  description = "CloudFront v2 access log를 S3로 전달한다. ALB 설정은 GitOps 소유다."
  type        = bool
  default     = false
}

variable "logs_bucket_arn" {
  description = "30-data의 정책 설정이 끝난 로그 버킷 ARN."
  type        = string
  default     = ""
  validation {
    condition     = !var.enable_access_logs || can(regex("^arn:aws[a-z-]*:s3:::[a-z0-9.-]+$", var.logs_bucket_arn))
    error_message = "로그 전달을 켜려면 logs_bucket_arn이 필요하다."
  }
}
