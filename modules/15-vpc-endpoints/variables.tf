variable "name_prefix" {
  description = "Endpoint 리소스 이름에 사용할 <project>-<environment> 접두사"
  type        = string
  nullable    = false

  validation {
    condition     = trimspace(var.name_prefix) != ""
    error_message = "name_prefix는 빈 문자열일 수 없다."
  }
}

variable "vpc_id" {
  description = "VPC Endpoint를 생성할 VPC ID"
  type        = string
  nullable    = false
}

variable "private_app_subnet_ids" {
  description = "Interface Endpoint ENI를 생성할 Private App Subnet ID 3개"
  type        = list(string)
  nullable    = false

  validation {
    condition = (
      length(var.private_app_subnet_ids) == 3 &&
      length(distinct(var.private_app_subnet_ids)) == 3
    )
    error_message = "private_app_subnet_ids는 서로 다른 Subnet ID 3개여야 한다."
  }
}

variable "private_app_subnet_cidrs" {
  description = "Endpoint Security Group에서 HTTPS 접근을 허용할 App Subnet CIDR 3개"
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
    error_message = "private_app_subnet_cidrs는 서로 다른 올바른 CIDR 3개여야 한다."
  }
}

variable "private_app_route_table_id" {
  description = "S3 Gateway Endpoint를 연결할 Private App Route Table ID"
  type        = string
  nullable    = false
}

variable "private_data_route_table_id" {
  description = "S3 Gateway Endpoint를 연결할 Private Data Route Table ID"
  type        = string
  nullable    = false
}

variable "common_tags" {
  description = "Root Module에서 전달하는 공통 AWS 태그"
  type        = map(string)
  nullable    = false
}
