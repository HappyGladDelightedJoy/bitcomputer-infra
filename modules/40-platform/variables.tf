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
