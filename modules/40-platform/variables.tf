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

variable "dns_zone_name" {
  description = "커스텀 도메인이 속한 Route53 퍼블릭 호스팅 존 이름. 비우면 DNS 레코드를 만들지 않는다"
  type        = string
  default     = ""
  nullable    = false
}

variable "dns_record_name" {
  description = "CloudFront를 가리킬 레코드 이름(FQDN). 비우면 DNS 레코드를 만들지 않는다"
  type        = string
  default     = ""
  nullable    = false
}

variable "dns_record_ttl" {
  description = "DNS 레코드 TTL(초). 구축마다 값이 바뀌므로 길게 두지 않는다"
  type        = number
  default     = 300

  validation {
    condition     = var.dns_record_ttl >= 60 && var.dns_record_ttl <= 3600
    error_message = "TTL은 60초 이상 3600초 이하여야 한다."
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

variable "bastion_ami_id" {
  description = "00-bootstrap Image Builder 가 구운 Bastion AMI ID. scripts/bake_bastion_ami.py 가 출력한다."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^ami-[0-9a-f]{8}([0-9a-f]{9})?$", var.bastion_ami_id))
    error_message = "ami- 로 시작하는 AMI ID 를 입력한다."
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

variable "enable_session_logging" {
  description = "Session Manager 세션 기록을 CloudWatch Logs로 보낸다. 계정·리전 공용 기본 설정 문서를 관리하므로 prod 루트만 켠다."
  type        = bool
  default     = false
  nullable    = false
}

variable "session_log_retention_days" {
  description = "Session Manager 세션 로그 보관 일수"
  type        = number
  default     = 30
  nullable    = false
}

variable "bastion_role_name" {
  description = "세션 로그 쓰기 정책을 붙일 20-security 의 Bastion IAM Role 이름"
  type        = string
  default     = ""
  nullable    = false

  validation {
    condition     = !var.enable_session_logging || trimspace(var.bastion_role_name) != ""
    error_message = "세션 로그를 켜려면 bastion_role_name이 필요하다."
  }
}
