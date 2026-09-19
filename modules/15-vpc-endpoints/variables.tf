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

variable "enable_cloudwatch_observability" {
  description = <<-EOT
    CloudWatch Container Insights(amazon-cloudwatch-observability 애드온)를 켤 때
    true. `monitoring`(CloudWatch 메트릭 API) 인터페이스 엔드포인트를 추가한다 -
    NAT 가 없어 에이전트가 메트릭을 보낼 다른 길이 없다. 로그는 이미 있는
    `logs` 엔드포인트로 간다. 기본 false (모니터링은 이번 범위 밖).
  EOT
  type        = bool
  default     = false
  nullable    = false
}

variable "enable_datadog_privatelink" {
  description = <<-EOT
    Datadog AP1 PrivateLink 엔드포인트(api·traces·logs·orchestrator)와 전용 SG 를 만들 때 true.
    Datadog 은 엔드포인트 서비스를 ap-northeast-1 에만 두어 교차 리전으로 붙는다.
    NAT 가 없어 OTel Collector 가 Datadog 으로 나갈 다른 길이 없다. 기본 false.
  EOT
  type        = bool
  default     = false
  nullable    = false
}

variable "private_app_subnet_azs" {
  description = <<-EOT
    private_app_subnet_ids 와 같은 순서의 AZ 이름 3개. Datadog 엔드포인트 서브넷을
    AZ ID 로 고를 때만 쓴다. enable_datadog_privatelink=false 면 비워 둬도 된다.
  EOT
  type        = list(string)
  default     = []
  nullable    = false

  validation {
    condition = (
      !var.enable_datadog_privatelink ||
      (length(var.private_app_subnet_azs) == 3 && length(distinct(var.private_app_subnet_azs)) == 3)
    )
    error_message = "enable_datadog_privatelink=true 면 private_app_subnet_azs는 서로 다른 AZ 이름 3개여야 한다."
  }
}
