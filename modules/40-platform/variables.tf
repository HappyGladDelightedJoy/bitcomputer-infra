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

variable "enable_cloudfront" {
  description = "Private ALB 생성 후 CloudFront 배포와 VPC Origin을 생성할지 여부"
  type        = bool
  default     = false
  nullable    = false
}

variable "alb_arn" {
  description = "CloudFront VPC Origin으로 사용할 Internal ALB ARN"
  type        = string
  default     = ""
  nullable    = false

  validation {
    condition = !var.enable_cloudfront || can(regex(
      "^arn:aws:elasticloadbalancing:ap-northeast-2:[0-9]{12}:loadbalancer/app/.+$",
      var.alb_arn
    ))
    error_message = "CloudFront 활성화 시 서울 리전의 유효한 ALB ARN이 필요하다."
  }
}

variable "waf_web_acl_arn" {
  description = "CloudFront에 연결할 us-east-1 CLOUDFRONT 스코프 WAF ARN"
  type        = string
  default     = null

  validation {
    condition = !var.enable_cloudfront || can(regex(
      "^arn:aws:wafv2:us-east-1:[0-9]{12}:global/webacl/.+$",
      var.waf_web_acl_arn
    ))
    error_message = "CloudFront 활성화 시 CLOUDFRONT 스코프 WAF ARN이 필요하다."
  }
}

variable "acm_certificate_arn" {
  description = "CloudFront Viewer용 us-east-1 ACM 인증서 ARN. null이면 기본 인증서 사용"
  type        = string
  default     = null

  validation {
    condition = var.acm_certificate_arn == null || can(regex(
      "^arn:aws:acm:us-east-1:[0-9]{12}:certificate/.+$",
      var.acm_certificate_arn
    ))
    error_message = "Viewer 인증서는 us-east-1 ACM 인증서여야 한다."
  }
}

variable "domain_name" {
  description = "CloudFront 커스텀 도메인. 기본 CloudFront 도메인을 사용하면 빈 문자열"
  type        = string
  default     = ""
  nullable    = false

  validation {
    condition     = var.domain_name == "" || var.acm_certificate_arn != null
    error_message = "커스텀 도메인을 설정하려면 ACM 인증서 ARN도 필요하다."
  }
}

variable "alb_security_group_id" {
  description = "ALB에 연결된 Security Group ID. CloudFront 인바운드 규칙은 Terraform에서 관리"
  type        = string
  default     = ""
  nullable    = false

  validation {
    condition = !(var.enable_cloudfront && var.manage_alb_ingress) || can(regex(
      "^sg-[0-9a-f]+$",
      var.alb_security_group_id
    ))
    error_message = "CloudFront ALB 인바운드 규칙을 Terraform에서 관리할 때는 ALB Security Group ID가 필요하다."
  }
}

variable "manage_alb_ingress" {
  description = "CloudFront에서 ALB로 접근하는 인바운드 규칙을 Terraform에서 관리할지 여부"
  type        = bool
  default     = false
  nullable    = false
}

variable "bastion_role_arn" {
  description = "20-security가 만든 Bastion IAM Role ARN. 도구 번들 S3 읽기 정책을 붙일 대상"
  type        = string
  default     = ""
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
  description = "CloudFront v2 Access Log를 S3로 전달할지 여부. ALB 로그 설정은 GitOps 소유다."
  type        = bool
  default     = false
  nullable    = false
}

variable "logs_bucket_arn" {
  description = "30-data의 버킷 정책 설정이 끝난 로그 버킷 ARN"
  type        = string
  default     = ""
  nullable    = false

  validation {
    condition     = !var.enable_access_logs || can(regex("^arn:aws[a-z-]*:s3:::[a-z0-9.-]+$", var.logs_bucket_arn))
    error_message = "로그 전달을 켜려면 logs_bucket_arn이 필요하다."
  }
}
