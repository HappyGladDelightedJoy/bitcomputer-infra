variable "enabled" {
  type    = bool
  default = false
}
variable "name_prefix" { type = string }
variable "common_tags" { type = map(string) }
variable "vpc_id" { type = string }
variable "subnet_ids" {
  type = list(string)
  validation {
    condition     = length(var.subnet_ids) >= 2
    error_message = "DMS subnet group에는 서로 다른 AZ의 subnet이 최소 2개 필요합니다."
  }
}
variable "source_cidrs" {
  type = set(string)
  validation {
    condition     = !var.enabled || length(var.source_cidrs) > 0
    error_message = "활성화한 failback DMS에는 VPN으로 도달하는 Cloud SQL CIDR이 필요합니다."
  }
}
variable "target_rds_security_group_id" { type = string }
variable "source_secret_arn" {
  type      = string
  sensitive = true
  default   = null
  validation {
    condition     = !var.enabled || (var.source_secret_arn != null && can(regex("^arn:aws[a-z-]*:secretsmanager:", var.source_secret_arn)))
    error_message = "Cloud SQL 접속 정보는 AWS Secrets Manager ARN으로 전달해야 합니다."
  }
}
variable "target_secret_arn" {
  type      = string
  sensitive = true
  default   = null
  validation {
    condition     = !var.enabled || (var.target_secret_arn != null && can(regex("^arn:aws[a-z-]*:secretsmanager:", var.target_secret_arn)))
    error_message = "RDS 접속 정보는 AWS Secrets Manager ARN으로 전달해야 합니다."
  }
}
variable "source_certificate_arn" {
  type    = string
  default = null
}
variable "source_database_name" {
  type    = string
  default = "bitcomputer"
}
variable "target_database_name" {
  type    = string
  default = "bitcomputer"
}
variable "replication_instance_class" {
  type    = string
  default = "dms.t3.medium"
}
variable "allocated_storage" {
  type    = number
  default = 50
}
variable "multi_az" {
  type    = bool
  default = true
}
variable "alarm_actions" {
  type    = list(string)
  default = []
}
