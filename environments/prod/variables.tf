variable "project_name" {
  description = "모든 자원 이름과 태그의 접두사."
  type        = string
  default     = "emr-platform"
}

variable "environment" {
  description = "prod | dev. VPC 부터 분리된다."
  type        = string
  default     = "prod"

  validation {
    condition     = contains(["prod", "dev"], var.environment)
    error_message = "environment 는 prod 또는 dev 여야 한다."
  }
}

variable "region" {
  description = <<-EOT
    기본 리전. CloudFront·WAF·ACM 은 이 값과 무관하게 us-east-1 을 쓴다
    (10-providers.tf 의 us_east_1 alias).
  EOT
  type        = string
  default     = "ap-northeast-2"
}

variable "vpc_cidr" {
  description = "prod 10.0.0.0/16 · dev 10.1.0.0/16. GCP DR 대역과 겹치지 않게 둔다."
  type        = string
}

variable "private_app_subnet_cidrs" {
  description = <<-EOT
    EKS 노드와 ALB 가 들어간다. AZ 순서(a·b·c)와 같은 순서로 준다.

    **/24 를 유지한다.** VPC CNI 는 파드마다 VPC IP 를 할당하므로 IP 를 먹는 것은
    노드 수가 아니라 파드 수다. /24 는 AWS 예약 5개를 빼고 251개이고, t3.medium
    노드 하나가 ENI 3개 x 6 IP 로 약 17개를 잡는다.
  EOT
  type        = list(string)

  validation {
    condition     = length(var.private_app_subnet_cidrs) == 3
    error_message = "AZ 3개에 하나씩, 정확히 3개여야 한다."
  }
}

variable "private_data_subnet_cidrs" {
  description = <<-EOT
    RDS · ElastiCache · AmazonMQ · EFS 마운트 타깃이 들어간다.

    앱과 서브넷을 나눈 이유가 IP 다. 같은 서브넷에 두면 데이터 자원이 잡는
    IP 만큼 파드 몫이 준다.
  EOT
  type        = list(string)

  validation {
    condition     = length(var.private_data_subnet_cidrs) == 3
    error_message = "AZ 3개에 하나씩, 정확히 3개여야 한다."
  }
}

variable "eks_cluster_name" {
  description = "Bastion이 조회하고 운영할 Production EKS Cluster 이름"
  type        = string
  default     = "emr-platform-prod-eks"

  validation {
    condition = (
      length(var.eks_cluster_name) >= 1 &&
      length(var.eks_cluster_name) <= 100 &&
      can(regex("^[0-9A-Za-z_-]*$", var.eks_cluster_name))
    )
    error_message = "eks_cluster_name은 유효한 EKS Cluster 이름이어야 한다."
  }
}

variable "rds_engine_version" {
  description = "RDS MySQL 엔진 버전"
  type        = string
  nullable    = false
}

variable "rds_parameter_group_family" {
  description = "RDS MySQL 파라미터 그룹 계열"
  type        = string
  nullable    = false
}

variable "enable_bastion_cluster_access" {
  description = "EKS 생성 후 Bastion의 클러스터 접근 설정을 활성화"
  type        = bool
  default     = false
  nullable    = false
}

variable "enable_karpenter" {
  description = "EKS 생성 후 Karpenter 지원 AWS 리소스를 생성할지 여부"
  type        = bool
  default     = false
  nullable    = false
}

variable "enable_argocd_cluster_access" {
  description = "Argo CD Capability 생성 후 클러스터 배포 권한을 연결할지 여부"
  type        = bool
  default     = false
  nullable    = false
}

variable "enable_cloudfront" {
  description = "Private ALB 생성 후 CloudFront와 WAF를 생성할지 여부"
  type        = bool
  default     = false
  nullable    = false
}

variable "alb_arn" {
  description = "CloudFront VPC Origin으로 사용할 Internal ALB ARN"
  type        = string
  default     = ""
  nullable    = false
}

variable "manage_alb_ingress" {
  description = "CloudFront에서 ALB로 접근하는 규칙을 Terraform에서 관리할지 여부"
  type        = bool
  default     = false
  nullable    = false
}

variable "alb_security_group_id" {
  description = "Terraform이 CloudFront 접근 규칙을 추가할 ALB Security Group ID"
  type        = string
  default     = ""
  nullable    = false
}

variable "acm_certificate_arn" {
  description = "CloudFront Viewer용 us-east-1 ACM 인증서 ARN"
  type        = string
  default     = null
}

variable "domain_name" {
  description = "CloudFront 커스텀 도메인. 기본 도메인을 사용하면 빈 문자열"
  type        = string
  default     = ""
  nullable    = false
}
