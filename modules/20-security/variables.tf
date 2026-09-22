variable "name_prefix" {
  description = "Security 리소스 이름에 사용할 <project>-<environment> 접두사"
  type        = string
  nullable    = false

  validation {
    condition     = trimspace(var.name_prefix) != ""
    error_message = "name_prefix는 빈 문자열일 수 없다."
  }
}

variable "vpc_id" {
  description = "Security Group을 생성할 VPC ID"
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^vpc-[0-9a-f]+$", var.vpc_id))
    error_message = "vpc_id는 올바른 VPC ID 형식이어야 한다."
  }
}

variable "vpc_cidr" {
  description = "VPC DNS Resolver 주소 계산에 사용할 VPC IPv4 CIDR"
  type        = string
  nullable    = false

  validation {
    condition     = can(cidrnetmask(var.vpc_cidr))
    error_message = "vpc_cidr는 올바른 IPv4 CIDR이어야 한다."
  }
}

variable "private_app_subnet_cidrs" {
  description = "EKS Node, Pod 및 ALB Target이 위치하는 Private App Subnet CIDR 3개"
  type        = list(string)
  nullable    = false

  validation {
    condition = (
      length(var.private_app_subnet_cidrs) == 3 &&
      length(distinct(var.private_app_subnet_cidrs)) == 3 &&
      alltrue([
        for cidr in var.private_app_subnet_cidrs :
        can(cidrnetmask(cidr))
      ])
    )
    error_message = "private_app_subnet_cidrs는 서로 다른 올바른 IPv4 CIDR 3개여야 한다."
  }
}

variable "vpc_endpoint_security_group_id" {
  description = "Bastion HTTPS Egress 대상으로 사용할 VPC Endpoint Security Group ID"
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^sg-[0-9a-f]+$", var.vpc_endpoint_security_group_id))
    error_message = "vpc_endpoint_security_group_id는 올바른 Security Group ID 형식이어야 한다."
  }
}

variable "eks_cluster_name" {
  description = "Bastion에 DescribeCluster 권한을 부여할 EKS Cluster 이름"
  type        = string
  nullable    = false

  validation {
    condition = (
      length(var.eks_cluster_name) >= 1 &&
      length(var.eks_cluster_name) <= 100 &&
      can(regex("^[0-9A-Za-z][0-9A-Za-z_-]*$", var.eks_cluster_name))
    )
    error_message = "eks_cluster_name은 유효한 EKS Cluster 이름이어야 한다."
  }
}

variable "common_tags" {
  description = "Root Module에서 전달하는 공통 AWS 태그"
  type        = map(string)
  nullable    = false
}

variable "enable_bastion_cluster_access" {
  description = "EKS 생성 후 Bastion의 클러스터 접근 설정을 활성화"
  type        = bool
  default     = false
  nullable    = false
}

variable "enable_cloudfront_waf" {
  description = "CloudFront용 WAF Web ACL을 생성할지 여부"
  type        = bool
  default     = false
  nullable    = false
}

variable "domain_name" {
  description = "직접 요청할 CloudFront 인증서 도메인. 빈 문자열이면 생성하지 않는다."
  type        = string
  default     = ""
  nullable    = false

  validation {
    condition     = var.domain_name == trimspace(var.domain_name)
    error_message = "domain_name 앞뒤에 공백을 포함할 수 없다."
  }
}

variable "enable_waf_logging" {
  description = "WAF 요청 로그를 us-east-1 CloudWatch Logs로 전달할지 여부"
  type        = bool
  default     = true
  nullable    = false
}

variable "waf_log_retention_days" {
  description = "WAF 로그 그룹 보관 일수"
  type        = number
  default     = 30
  nullable    = false
}
variable "rds_replication_cidrs" {
  type        = set(string)
  default     = []
  description = "VPN 복제 전용 source CIDR. RDS 이외의 서비스에는 적용하지 않습니다."
  validation {
    condition     = alltrue([for c in var.rds_replication_cidrs : can(cidrnetmask(c)) && !endswith(c, "/0")])
    error_message = "복제 source에는 기본 경로를 사용할 수 없습니다."
  }
}

variable "efs_failback_cidrs" {
  type        = set(string)
  default     = []
  description = "VPN을 통해 EFS 2049에 접근할 GCP 파일 복사 호스트 CIDR."
  validation {
    condition     = alltrue([for c in var.efs_failback_cidrs : can(cidrnetmask(c)) && !endswith(c, "/0")])
    error_message = "파일 반환 source에는 기본 경로를 사용할 수 없습니다."
  }
}
