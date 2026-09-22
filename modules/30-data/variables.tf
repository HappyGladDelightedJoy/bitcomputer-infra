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
  description = "Legacy VPC input retained for existing callers; subnet and service SG IDs define placement."
  type        = string
  default     = null
}

variable "private_data_subnet_ids" {
  description = "RDS·ElastiCache·AmazonMQ·EFS Mount Target을 배치할 Private Data Subnet ID 3개"
  type        = list(string)
  nullable    = false

  validation {
    condition = (
      length(var.private_data_subnet_ids) == 3 &&
      length(distinct(var.private_data_subnet_ids)) == 3 &&
      alltrue([for id in var.private_data_subnet_ids : can(regex("^subnet-[0-9a-f]+$", id))])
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

variable "redis_parameter_group_family" {
  description = "ElastiCache Redis 파라미터 그룹 family. 7.x 는 마이너 버전과 무관하게 redis7 하나다."
  type        = string
  default     = "redis7"
  nullable    = false

  validation {
    condition = try(
      var.redis_parameter_group_family == "redis${split(".", var.redis_engine_version)[0]}" ||
      var.redis_parameter_group_family == "redis${split(".", var.redis_engine_version)[0]}.x",
      false
    )
    error_message = "The Redis parameter family must match the engine major version."
  }
}

variable "redis_maxmemory_policy" {
  description = <<-EOT
    Redis 축출 정책. 기본값 volatile-ttl 은 TTL 이 짧은 키부터 버려서, 120~600초짜리 읽기
    캐시가 최대 28800초짜리 로그아웃 토큰 블랙리스트보다 먼저 축출되게 한다. 엔진 기본값
    volatile-lru 로 두면 조회가 뜸한 블랙리스트 키가 먼저 밀려나 로그아웃이 풀릴 수 있다.
  EOT
  type        = string
  default     = "volatile-ttl"
  nullable    = false

  validation {
    condition = contains([
      "volatile-lru", "allkeys-lru", "volatile-lfu", "allkeys-lfu",
      "volatile-random", "allkeys-random", "volatile-ttl", "noeviction",
    ], var.redis_maxmemory_policy)
    error_message = "maxmemory-policy must be one of the values ElastiCache allows for the redis7 family."
  }
}

variable "mq_instance_type" {
  description = <<-EOT
    AmazonMQ 브로커 인스턴스 타입. `mq.t3.micro`는 선택지가 아니다 — 신규 생성이
    막혔고 RabbitMQ 4.2는 mq.m7g 계열에서만 지원한다.
  EOT
  type        = string
  default     = "mq.m7g.medium"

  validation {
    condition     = !startswith(var.mq_engine_version, "4.2") || startswith(var.mq_instance_type, "mq.m7g.")
    error_message = "RabbitMQ 4.2 requires an mq.m7g instance type."
  }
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

variable "rds_allocated_storage" {
  description = "RDS 초기 gp3 용량(GiB)."
  type        = number
  default     = 20

  validation {
    condition     = var.rds_allocated_storage >= 20
    error_message = "RDS gp3는 최소 20GiB가 필요하다."
  }
}

variable "rds_max_allocated_storage" {
  description = "RDS 자동 확장 상한(GiB)."
  type        = number
  default     = 100

  validation {
    condition     = var.rds_max_allocated_storage >= ceil(var.rds_allocated_storage * 1.1)
    error_message = "자동 확장 상한은 초기 용량보다 최소 10% 커야 한다."
  }
}

variable "rds_backup_window" {
  description = "RDS 자동 백업 창(UTC)."
  type        = string
  default     = "18:00-19:00"
}

variable "rds_maintenance_window" {
  description = "RDS 정비 창(UTC), 백업 창과 분리."
  type        = string
  default     = "mon:19:30-mon:20:30"
}

variable "rds_log_retention_days" {
  description = "RDS error/slowquery CloudWatch 보관 일수."
  type        = number
  default     = 30
}

variable "rds_slow_query_threshold_seconds" {
  description = "MySQL long_query_time(초)."
  type        = number
  default     = 2

  validation {
    condition     = var.rds_slow_query_threshold_seconds >= 0
    error_message = "슬로우 쿼리 임계값은 0 이상이어야 한다."
  }
}

variable "logs_ia_transition_days" {
  description = "로그 Standard-IA 전환 일수. null이면 전환하지 않는다."
  type        = number
  default     = 30

  validation {
    condition     = var.logs_ia_transition_days == null ? true : var.logs_ia_transition_days >= 30
    error_message = "Standard-IA는 최소 30일 이후 전환한다."
  }
}

variable "logs_glacier_transition_days" {
  description = "로그 Glacier IR 전환 일수. 기본 null; 365일 보관 예시는 90일."
  type        = number
  default     = null

  validation {
    condition     = var.logs_glacier_transition_days == null ? true : var.logs_glacier_transition_days >= coalesce(var.logs_ia_transition_days, 0) + 30
    error_message = "Glacier IR 전환은 IA 최소 저장 기간 30일 이후여야 한다."
  }
}

variable "logs_expiration_days" {
  description = "로그 최신 객체 만료 일수. 기존 prod의 90일 기본값 유지."
  type        = number
  default     = 90

  validation {
    condition     = var.logs_expiration_days >= max(coalesce(var.logs_ia_transition_days, 0) + 30, var.logs_glacier_transition_days == null ? 1 : var.logs_glacier_transition_days + 90)
    error_message = "로그 만료는 IA 30일 및 Glacier IR 90일 최소 저장 기간 이후여야 한다."
  }
}

variable "logs_noncurrent_expiration_days" {
  description = "로그 이전 버전 보관 일수."
  type        = number
  default     = 30
}

variable "xray_ia_transition_days" {
  description = "X-ray Standard-IA 전환 일수. 최신 객체 자동 만료는 하지 않는다."
  type        = number
  default     = 60

  validation {
    condition     = var.xray_ia_transition_days >= 30
    error_message = "X-ray IA 전환은 최소 30일 이후여야 한다."
  }
}

variable "xray_noncurrent_expiration_days" {
  description = "X-ray 이전 버전 보관 일수. 기존 prod 기본값 유지."
  type        = number
  default     = 30
}

variable "redis_snapshot_retention_days" {
  description = "Redis 자동 스냅샷 보관 일수."
  type        = number
  default     = 7

  validation {
    condition     = var.redis_snapshot_retention_days >= 0 && var.redis_snapshot_retention_days <= 35
    error_message = "Redis 스냅샷 보관은 0~35일이다."
  }
}

variable "redis_snapshot_window" {
  description = "Redis 스냅샷 창(UTC)."
  type        = string
  default     = "17:00-18:00"
}

variable "redis_maintenance_window" {
  description = "Redis 정비 창(UTC)."
  type        = string
  default     = "sun:18:30-sun:19:30"
}

variable "mq_log_group_name" {
  description = "루트가 넘기는 general 로그 그룹 이름. 비어 있으면 보관 기간 관리를 보류한다."
  type        = string
  default     = ""

  validation {
    condition     = var.mq_log_group_name == "" || can(regex("^/aws/amazonmq/broker/b-[a-z0-9-]+/general$", var.mq_log_group_name))
    error_message = "브로커 output의 실제 /aws/amazonmq/broker/b-.../general 이름을 입력한다."
  }
}

variable "mq_log_retention_days" {
  description = "import한 Amazon MQ general 로그 보관 일수."
  type        = number
  default     = 30
}

variable "backup_schedule" {
  description = "AWS Backup 스케줄(UTC)."
  type        = string
  default     = "cron(0 3 * * ? *)"
}

variable "backup_start_window" {
  description = "백업 시작 유예 시간(분)."
  type        = number
  default     = 60

  validation {
    condition     = var.backup_start_window >= 60
    error_message = "AWS Backup 시작 창은 최소 60분이다."
  }
}

variable "backup_completion_window" {
  description = "백업 시작 후 완료 제한(분)."
  type        = number
  default     = 180

  validation {
    condition     = var.backup_completion_window > 0
    error_message = "백업 완료 창은 양수여야 한다."
  }
}

variable "backup_selection_tag_key" {
  description = "GitOps EBS StorageClass tagSpecification의 키."
  type        = string
  default     = "Backup"

  validation {
    condition     = trimspace(var.backup_selection_tag_key) != ""
    error_message = "백업 태그 키는 비어 있을 수 없다."
  }
}

variable "backup_selection_tag_value" {
  description = "GitOps EBS StorageClass tagSpecification의 값. dev는 dev를 사용한다."
  type        = string
  default     = "true"

  validation {
    condition     = trimspace(var.backup_selection_tag_value) != ""
    error_message = "백업 태그 값은 비어 있을 수 없다."
  }
}

variable "enable_data_alarms" {
  description = "RDS CPU/여유 스토리지 경보를 생성한다."
  type        = bool
  default     = false
}

variable "data_alarm_actions" {
  description = "RDS 경보 알림 대상 SNS ARN 목록. 빈 목록이면 콘솔 경보만 생성한다."
  type        = list(string)
  default     = []
}

# Main data-integration interfaces with established branch defaults.
variable "rds_parameter_group_family" {
  description = "RDS MySQL parameter family; must match the engine major/minor version."
  type        = string
  default     = "mysql8.4"
  nullable    = false

  validation {
    condition     = try(var.rds_parameter_group_family == "mysql${join(".", slice(split(".", var.rds_engine_version), 0, 2))}", false)
    error_message = "The RDS parameter family must match the MySQL engine major/minor version."
  }
}

variable "rds_db_name" {
  description = "Initial database name. Changes require a state/replacement and application contract review."
  type        = string
  default     = "bitcomputer"
  nullable    = false
}

variable "rds_master_username" {
  description = "RDS master username. Preserve the deployed value to avoid replacement."
  type        = string
  default     = "emr_admin"
  nullable    = false
}

variable "rds_master_user_secret_kms_key_id" {
  description = "Optional CMK ARN for the RDS-managed password secret. null preserves the AWS-managed key. Existing secrets require separate migration review."
  type        = string
  default     = null
}

variable "efs_performance_mode" {
  description = "EFS performance mode; maxIO requires bursting throughput."
  type        = string
  default     = "generalPurpose"
  nullable    = false

  validation {
    condition     = contains(["generalPurpose", "maxIO"], var.efs_performance_mode) && (var.efs_performance_mode != "maxIO" || var.efs_throughput_mode == "bursting")
    error_message = "Use generalPurpose, or maxIO with bursting throughput."
  }
}

variable "efs_throughput_mode" {
  description = "EFS elastic or bursting throughput. Provisioned throughput is not configured by this module."
  type        = string
  default     = "elastic"
  nullable    = false

  validation {
    condition     = contains(["elastic", "bursting"], var.efs_throughput_mode)
    error_message = "efs_throughput_mode must be elastic or bursting."
  }
}

variable "enable_cloudtrail" {
  description = "관리 이벤트 trail을 만들어 로그 버킷(cloudtrail/ 접두사)과 CloudWatch Logs로 보낸다."
  type        = bool
  default     = false
  nullable    = false
}

variable "cloudtrail_log_retention_days" {
  description = "CloudTrail CloudWatch 로그 그룹 보관 일수. S3 사본은 로그 버킷 수명주기를 따른다."
  type        = number
  default     = 30
  nullable    = false
}

variable "enable_redis_slow_log" {
  description = "Redis slow-log를 CloudWatch Logs로 보낸다. 운영 중인 replication group을 제자리 수정한다."
  type        = bool
  default     = false
  nullable    = false
}

variable "redis_log_retention_days" {
  description = "Redis slow-log CloudWatch 보관 일수."
  type        = number
  default     = 30
  nullable    = false
}

variable "redis_apply_immediately" {
  description = "Redis 변경을 정비 창을 기다리지 않고 즉시 적용한다. 로그 전달을 켜는 apply에서만 true."
  type        = bool
  default     = false
  nullable    = false
}
variable "enable_external_replication" {
  type    = bool
  default = false
  validation {
    condition     = !var.enable_external_replication || var.rds_backup_retention_days > 0
    error_message = "RDS binlog 복제에는 1일 이상의 자동 백업 보관 기간이 필요합니다."
  }
}

variable "enable_failback_target" {
  description = "GCP Cloud SQL에서 AWS RDS로 되돌릴 DMS target 설정을 활성화합니다."
  type        = bool
  default     = false
}
