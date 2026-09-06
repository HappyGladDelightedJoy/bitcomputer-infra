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
  description = "ElastiCache/AmazonMQ Subnet Group 등에 필요한 VPC ID"
  type        = string
  nullable    = false
}

variable "private_data_subnet_ids" {
  description = "RDS·ElastiCache·AmazonMQ·EFS Mount Target을 배치할 Private Data Subnet ID 3개"
  type        = list(string)
  nullable    = false

  validation {
    condition = (
      length(var.private_data_subnet_ids) == 3 &&
      length(distinct(var.private_data_subnet_ids)) == 3
    )
    error_message = "private_data_subnet_ids는 서로 다른 Subnet ID 3개여야 한다."
  }
}

variable "rds_security_group_id" {
  description = "20-security 모듈이 만든 rds 전용 Security Group ID"
  type        = string
  nullable    = false
}

variable "elasticache_security_group_id" {
  description = "20-security 모듈이 만든 elasticache 전용 Security Group ID"
  type        = string
  nullable    = false
}

variable "amazonmq_security_group_id" {
  description = "20-security 모듈이 만든 amazonmq 전용 Security Group ID"
  type        = string
  nullable    = false
}

variable "efs_security_group_id" {
  description = "20-security 모듈이 만든 efs 전용 Security Group ID"
  type        = string
  nullable    = false
}

variable "rds_kms_key_arn" {
  description = "20-security 모듈이 만든 RDS 전용 고객 관리형 KMS 키 ARN"
  type        = string
  nullable    = false
}

variable "rds_instance_class" {
  description = "RDS 인스턴스 클래스"
  type        = string
  default     = "db.t3.medium"
}

variable "rds_engine_version" {
  description = "RDS MySQL 엔진 버전"
  type        = string
  default     = "8.4"
}

variable "rds_multi_az" {
  description = "RDS Multi-AZ 활성화 여부"
  type        = bool
  default     = true
}

variable "rds_backup_retention_days" {
  description = "RDS 자동 백업 보존 기간(일)"
  type        = number
  default     = 7
}

variable "rds_deletion_protection" {
  description = "RDS 삭제 보호 활성화 여부"
  type        = bool
  default     = true
}

variable "redis_node_type" {
  description = "ElastiCache Redis 노드 타입"
  type        = string
  default     = "cache.t3.medium"
}

variable "redis_engine_version" {
  description = "ElastiCache Redis 엔진 버전"
  type        = string
  default     = "7.1"
}

variable "redis_replicas" {
  description = <<-EOT
    Primary 외 Replica 개수. 0이면 단일 노드로 두고 Multi-AZ/자동 장애 조치를
    끈다 — Replica가 없으면 장애 조치할 대상이 없어서다.
  EOT
  type        = number
  default     = 1
}

variable "mq_instance_type" {
  description = <<-EOT
    AmazonMQ 브로커 인스턴스 타입. `mq.t3.micro`는 선택지가 아니다 — 신규 생성이
    막혔고 RabbitMQ 4.2는 mq.m7g 계열에서만 지원한다.
  EOT
  type        = string
  default     = "mq.m7g.medium"
}

variable "mq_engine_version" {
  description = "AmazonMQ RabbitMQ 엔진 버전"
  type        = string
  default     = "4.2"
}

variable "mq_deployment_mode" {
  description = "AmazonMQ 배포 모드. CLUSTER_MULTI_AZ는 Subnet 3개, SINGLE_INSTANCE는 1개가 필요하다."
  type        = string
  default     = "CLUSTER_MULTI_AZ"

  validation {
    condition     = contains(["CLUSTER_MULTI_AZ", "SINGLE_INSTANCE"], var.mq_deployment_mode)
    error_message = "mq_deployment_mode는 CLUSTER_MULTI_AZ 또는 SINGLE_INSTANCE여야 한다."
  }
}

variable "mq_username" {
  description = "AmazonMQ RabbitMQ 관리자 사용자명"
  type        = string
  default     = "emradmin"
}

variable "efs_transition_to_ia" {
  description = "EFS Standard-IA로 전환할 미접근 기간"
  type        = string
  default     = "AFTER_30_DAYS"
}

variable "backup_retention_days" {
  description = "AWS Backup 보존 기간(일)"
  type        = number
  default     = 7
}
