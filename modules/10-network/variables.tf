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

variable "cluster_name" {
  description = "EKS 클러스터 이름. Private App Subnet의 EKS·Karpenter 탐색 태그에 사용"
  type        = string
  nullable    = false

  validation {
    condition     = trimspace(var.cluster_name) != ""
    error_message = "cluster_name은 빈 문자열일 수 없다."
  }
}
