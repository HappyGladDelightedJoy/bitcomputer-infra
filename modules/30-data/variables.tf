#===============
# 공통
#===============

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

variable "private_data_subnet_ids" {
  description = "AZ 순서에 대응하는 Private Data Subnet ID 3개"
  type        = list(string)
  nullable    = false

  validation {
    condition     = length(var.private_data_subnet_ids) == 3
    error_message = "Private Data Subnet은 서로 다른 올바른 Subnet ID 3개여야 한다."
  }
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


#===============
# RDS variables
#===============

variable "name_prefix" {
  description = "리소스 이름 접두사"
  type        = string
}

variable "common_tags" {
  description = "모든 리소스에 공통으로 붙일 태그"
  type        = map(string)
  default     = {}
}


variable "private_data_subnet_ids" {
  description = "RDS 를 배치할 프라이빗 서브넷 ID 목록 (Multi-AZ 이므로 최소 2 개)"
  type        = list(string)
}

variable "data_sg_id" {
  description = "RDS 에 붙일 보안 그룹 ID (앱 SG → 이 SG 3306 인그레스 규칙 필요)"
  type        = string
}

# 이유: 로컬 compose 의 MySQL 버전과 반드시 일치시킬 것.
variable "rds_engine_version" {
  description = "MySQL 엔진 버전 (로컬 compose 와 일치)"
  type        = string
}

# 이유: engine_version 의 메이저.마이너 조합과 일치해야 한다.
#       예: engine_version = "8.0.35" → family = "mysql8.0"
variable "rds_parameter_group_family" {
  description = "파라미터 그룹 family (예: mysql8.0)"
  type        = string
}

variable "rds_instance_class" {
  description = "인스턴스 클래스"
  type        = string
  default     = "db.t3.medium"
}


variable "rds_allocated_storage" {
  description = "초기 할당 스토리지 (GiB)"
  type        = number
  default     = 20
}

variable "rds_max_allocated_storage" {
  description = "오토스케일 상한 (GiB)"
  type        = number
  default     = 100
}


# 이유: 적재 스크립트가 이 이름을 본다. 변경 시 스크립트 동시 수정.
variable "rds_db_name" {
  description = "초기 데이터베이스 이름"
  type        = string
  default     = "bitcomputer"
}

variable "rds_master_username" {
  description = "마스터 사용자명 (비밀번호는 Secrets Manager 가 관리)"
  type        = string
  default     = "admin"
}


variable "rds_backup_retention_days" {
  description = "자동 백업 보관 일수"
  type        = number
  default     = 7
}

# 이유: UTC 기준. backup_window 와 maintenance_window 는 서로 겹치지 않게.
#       "18:00-19:00" 은 KST 03:00-04:00 (트래픽 저점).
variable "rds_backup_window" {
  description = "자동 백업 시간대 (UTC, hh24:mi-hh24:mi)"
  type        = string
  default     = "18:00-19:00"
}

# 이유: UTC 기준. "Mon:19:30-Mon:20:30" 은 KST 월요일 04:30-05:30.
variable "rds_maintenance_window" {
  description = "유지보수 시간대 (UTC, ddd:hh24:mi-ddd:hh24:mi)"
  type        = string
  default     = "Mon:19:30-Mon:20:30"
}


variable "rds_log_retention_days" {
  description = "CloudWatch 로그 보관 일수 (error/slowquery 공통 적용)"
  type        = number
  default     = 30
}

# 이유: 이 시간(초) 이상 걸린 쿼리만 슬로우 쿼리로 기록. 너무 작게 두면
#       로그가 폭증한다.
variable "rds_slow_query_threshold_seconds" {
  description = "슬로우 쿼리 판정 임계 (초, long_query_time 파라미터)"
  type        = string
  default     = "2"
}


#===============
# efs variables
#===============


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

#===============
# ElastiCache Redis variables
#===============


variable "redis_engine_version" {
  description = "Redis 엔진 버전. IAM Auth 를 쓰려면 7.0 이상 필요"
  type        = string
  default     = "7.1"
}

/*
variable "redis_parameter_group_family" {
  description = "engine_version 시리즈. 7.x -> redis7"
  type        = string
  default     = "redis7"
}
*/

variable "redis_node_type" {
  description = "노드 인스턴스 타입. 상위 README 확정값"
  type        = string
  default     = "cache.t3.medium"
}

variable "redis_replicas" {
  description = "Replica 노드 수. 0이면 장애 조치 불가"
  type        = number
  default     = 2  
}

variable "redis_snapshot_retention_days" {
  description = "자동 스냅샷 보존 일수. 0 이면 스냅샷 비활성"
  type        = number
  default     = 7
}

variable "redis_snapshot_window" {
  description = "스냅샷 창 (UTC). 예: 17:00-18:00 = KST 02:00-03:00"
  type        = string
  default     = "17:00-18:00"
}

variable "redis_maintenance_window" {
  description = "유지보수 창 (UTC). 예: sun:18:30-sun:19:30 = KST 일 03:30-04:30"
  type        = string
  default     = "sun:18:30-sun:19:30"
}

variable "redis_log_retention_days" {
  description = "CloudWatch 로그 보존 일수"
  type        = number
  default     = 30
}

#===============
# AmazonMQ variables
#===============

variable "mq_username" {
  description = "AmazonMQ 관리자 계정. RabbitMQ는 admin 권한"
  type        = string
  default     = "admin"
}

variable "mq_deployment_mode" {
  description = "브로커 배포 모드. CLUSTER_MULTI_AZ | SINGLE_INSTANCE"
  type        = string
  default     = "CLUSTER_MULTI_AZ"

  validation {
    condition     = contains(["CLUSTER_MULTI_AZ", "SINGLE_INSTANCE"], var.mq_deployment_mode)
    error_message = "mq_deployment_mode는 CLUSTER_MULTI_AZ 또는 SINGLE_INSTANCE 여야 한다."
  }
}

variable "mq_engine_version" {
  description = "RabbitMQ 엔진 버전. 4.2 확정. 정확한 마이너 버전은 aws mq describe-broker-engine-types 로 확인"
  type        = string
  default     = "4.2.0"
}

variable "mq_instance_type" {
  description = "브로커 인스턴스 타입. RabbitMQ 4.2 는 mq.m7g 계열만 지원"
  type        = string
  default     = "mq.m7g.medium"

  validation {
    condition     = can(regex("^mq\\.m7g\\.", var.mq_instance_type))
    error_message = "RabbitMQ 4.2 는 mq.m7g 계열만 지원. mq.t3.micro 는 2026-10-01 지원 종료."
  }
}

variable "mq_log_retention_days" {
  description = "CloudWatch 로그 보존 일수"
  type        = number
  default     = 30
}

#===============
# AWS Backup variables
#===============

variable "name_prefix" {
  description = "리소스 이름 접두사"
  type        = string
}

variable "common_tags" {
  description = "모든 리소스에 공통으로 붙일 태그"
  type        = map(string)
  default     = {}
}

variable "backup_schedule" {
  description = "백업 스케줄 (cron 표현식, UTC)"
  type        = string
  default     = "cron(0 3 * * ? *)"
}

# 이유: 스케줄 시각 이후 이 시간 안에 백업이 시작되어야 함. 60 분은 AWS
#       기본값이며 대부분 상황에서 충분.
variable "backup_start_window" {
  description = "백업 시작 유예 시간 (분)"
  type        = number
  default     = 60
}

# 이유: 시작 후 이 시간 안에 완료되지 못하면 실패 처리. ArangoDB 볼륨이
#       수 TB 로 커지면 상향 필요.
variable "backup_completion_window" {
  description = "백업 완료 제한 시간 (분)"
  type        = number
  default     = 180
}

variable "backup_retention_days" {
  description = "백업 보관 일수"
  type        = number
  default     = 30
}


# GitOps 레포의 StorageClass tagSpecification 과 정확히 일치해야 한다.
# 값 변경 시 반드시 양쪽을 함께 수정할 것.
variable "backup_selection_tag_key" {
  description = "대상 EBS 볼륨의 태그 키 (StorageClass tagSpecification 과 일치 필요)"
  type        = string
  default     = "Backup"
}

variable "backup_selection_tag_value" {
  description = "대상 EBS 볼륨의 태그 값 (StorageClass tagSpecification 과 일치 필요)"
  type        = string
  default     = "true"
}