variable "service_domain" {
  type        = string
  default     = null
  description = "수동 DNS 전환에 사용할 서비스 도메인. null이면 HTTPS 진입점 준비를 생략합니다."
  validation {
    condition     = var.service_domain == null || can(regex("^[a-z0-9][a-z0-9.-]*\\.[a-z]{2,}$", var.service_domain))
    error_message = "와일드카드나 URL이 아닌 소문자 도메인이 필요합니다."
  }
}

variable "sql_availability_type" {
  type        = string
  default     = "REGIONAL"
  description = "외부 복제본은 생성 후 HA 변경이 불가하므로 기존 ZONAL은 명시적으로 유지합니다."
  validation {
    condition     = contains(["REGIONAL", "ZONAL"], var.sql_availability_type)
    error_message = "SQL availability는 REGIONAL 또는 ZONAL이어야 합니다."
  }
}
variable "secondary_zone" {
  type        = string
  default     = null
  description = "null이면 primary가 a일 때 b, 그 외에는 a를 사용합니다. 배포 전 해당 리전의 zone 가용성을 확인합니다."
  validation {
    condition     = var.secondary_zone == null ? true : can(regex("^${var.region}-[a-z]$", var.secondary_zone)) && var.secondary_zone != var.zone
    error_message = "secondary_zone은 같은 region의 다른 zone이어야 합니다."
  }
}
variable "redis_tier" {
  type    = string
  default = "STANDARD_HA"
  validation {
    condition     = contains(["STANDARD_HA", "BASIC"], var.redis_tier)
    error_message = "Redis tier는 STANDARD_HA 또는 BASIC이어야 합니다."
  }
}

variable "sql_replica_lag_threshold_seconds" {
  type        = number
  default     = 60
  description = "복제 지연 경보 임계값(초). 측정된 RPO 보장값이 아닙니다."
  validation {
    condition     = var.sql_replica_lag_threshold_seconds > 0
    error_message = "복제 지연 임계값은 양수여야 합니다."
  }
}
variable "redis_primary_zone" {
  type        = string
  default     = null
  description = "기존 Redis 인스턴스의 zone 보존용. 새 환경은 null로 zone을 따릅니다."
}
variable "sql_primary_zone" {
  type        = string
  default     = null
  description = "기존 SQL 인스턴스의 zone 보존용. 새 환경은 null로 zone을 따릅니다."
}
