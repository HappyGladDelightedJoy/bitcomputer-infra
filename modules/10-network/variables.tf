variable "name_prefix" {
  description = "리소스 이름에 사용할 <project>-<environment> 접두사"
  type        = string
  nullable    = false

  validation {
    condition     = trimspace(var.name_prefix) != ""
    error_message = "name_prefix는 빈 문자열일 수 없다."
  }
}

variable "vpc_cidr" {
  description = "환경별 VPC IPv4 CIDR"
  type        = string
  nullable    = false

  validation {
    condition     = can(cidrnetmask(var.vpc_cidr))
    error_message = "vpc_cidr는 올바른 IPv4 CIDR이어야 한다."
  }
}

variable "azs" {
  description = "Subnet을 생성할 3개 Availability zone. 입력 순서를 유지한다."
  type        = list(string)
  nullable    = false

  validation {
    condition = (
      length(var.azs) == 3 &&
      length(distinct(var.azs)) == 3
    )
    error_message = "azs는 서로 다른 Availability zone 3개여야 한다."
  }
}

variable "private_app_subnet_cidrs" {
  description = "AZ 순서에 대응하는 Private App Subnet /24 CIDR 3개"
  type        = list(string)
  nullable    = false

  validation {
    condition = (
      length(var.private_app_subnet_cidrs) == 3 &&
      length(distinct(var.private_app_subnet_cidrs)) == 3 &&
      alltrue([
        for cidr in var.private_app_subnet_cidrs :
        can(cidrnetmask(cidr)) && endswith(cidr, "/24")
      ])
    )
    error_message = "Private App Subnet은 서로 다른 올바른 /24 CIDR 3개여야 한다."
  }
}

variable "private_data_subnet_cidrs" {
  description = "AZ 순서에 대응하는 Private Data Subnet /24 CIDR 3개"
  type        = list(string)
  nullable    = false

  validation {
    condition = (
      length(var.private_data_subnet_cidrs) == 3 &&
      length(distinct(var.private_data_subnet_cidrs)) == 3 &&
      alltrue([
        for cidr in var.private_data_subnet_cidrs :
        can(cidrnetmask(cidr)) && endswith(cidr, "/24")
      ])
    )
    error_message = "Private Data Subnet은 서로 다른 올바른 /24 CIDR 3개여야 한다."
  }
}

variable "common_tags" {
  description = "Root Module에서 전달하는 공통 AWS 태그"
  type        = map(string)
  nullable    = false
}

variable "eks_cluster_name" {
  description = "Private App Subnet의 Karpenter Discovery Tag에 사용할 EKS Cluster 이름"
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

variable "enable_flow_logs" {
  description = "거부된 VPC 흐름만 CloudWatch Logs로 보내는 Flow Log를 만든다. 루트의 enable_observability_pipeline을 받는다."
  type        = bool
  default     = false
  nullable    = false
}

variable "flow_log_retention_days" {
  description = "REJECT Flow Log 로그 그룹 보관 일수"
  type        = number
  default     = 14
  nullable    = false
}
