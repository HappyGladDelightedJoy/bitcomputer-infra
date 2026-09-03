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


variable "private_data_subnet_cidrs" {
  description = "AZ 순서에 대응하는 Private Data Subnet /24 CIDR 3개"
  type        = list(string)
  nullable    = false

  validation {
    condition = (
      length(var.private_data_subnet_ids) == 3 &&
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

variable "data_sg_id" {
  description = "20-security 모듈이 만든 데이터 계층(30-data) 공용 Security Group ID"
  type        = string
  nullable    = false
}

variable "efs_transition_to_ia" {
  description = "EFS Standard-IA로 전환할 미접근 기간"
  type        = string
  default     = "AFTER_30_DAYS"
}

variable "efs_performance_mode" {
  description = "EFS 성능 모드. 기본값: generalPurpose"
  type        = string
  default     = "generalPurpose"
}

variable "efs_throughput_mode" {
  description = "EFS Throughput 모드. 기본값: Elastic"
  type        = string
  default     = "Elastic"
}

#===============
# s3 bucket variables
#===============

variable "s3_kms_key_arn" {
  description = "S3 SSE-KMS 용 CMK ARN. 20-security 가 만든 자동 회전 CMK"
  type        = string
}

variable "logs_ia_transition_days" {
  description = "로그 버킷 IA 전환 일수"
  type        = number
  default     = 30
}

variable "logs_glacier_transition_days" {
  description = "로그 버킷 Glacier IR 전환 일수"
  type        = number
  default     = 90
}

variable "logs_expiration_days" {
  description = "로그 버킷 객체 만료 일수. 감사/규정 요건 있으면 크게 조정"
  type        = number
  default     = 365
}

variable "xray_ia_transition_days" {
  description = "xray 산출물 IA 전환 일수. 산출물은 만료를 걸지 않음"
  type        = number
  default     = 60
}