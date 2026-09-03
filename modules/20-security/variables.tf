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

variable "vpc_id" {
  description = "Security Group을 생성할 VPC ID"
  type        = string
  nullable    = false
}

variable "private_app_subnet_cidrs" {
  description = "데이터 SG의 Ingress 소스로 사용할 Private App Subnet CIDR 3개"
  type        = list(string)
  nullable    = false

  validation {
    condition = (
      length(var.private_app_subnet_cidrs) == 3 &&
      length(distinct(var.private_app_subnet_cidrs)) == 3 &&
      alltrue([
        for cidr in var.private_app_subnet_cidrs : can(cidrnetmask(cidr))
      ])
    )
    error_message = "private_app_subnet_cidrs는 서로 다른 올바른 CIDR 3개여야 한다."
  }
}

variable "domain_name" {
  description = <<-EOT
    CloudFront에 붙일 커스텀 도메인. 빈 문자열이면 ACM 인증서를 만들지 않는다.

    Route53에 검증 레코드를 자동 생성하지 않는다 — 이 계정이 도메인의 DNS를
    관리한다는 보장이 없어서다. 필요하면 acm_validation_records 출력을 보고
    DNS provider에 손으로 등록한다.
  EOT
  type        = string
  default     = ""
}
