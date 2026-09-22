variable "project_id" { type = string }
variable "name" { type = string }
variable "region" { type = string }
variable "zone" {
  type = string
  validation {
    condition     = can(regex("^${var.region}-[a-z]$", var.zone))
    error_message = "zone은 선택한 region에 속해야 합니다."
  }
}
variable "network" { type = string }
variable "psa_range_name" { type = string }
variable "enabled" {
  type    = bool
  default = false
}
variable "create_database" {
  type        = bool
  default     = true
  description = "DMS 초기 적재 대상은 비어 있어야 하므로 DMS 사용 시 false입니다."
}
variable "dms_replica_mode" {
  type        = bool
  default     = false
  description = "DMS가 기존 destination을 read replica로 강등한 동안 true입니다. 이 단계에서는 자동 백업을 활성화할 수 없습니다."
}
variable "tier" {
  type    = string
  default = "db-custom-2-7680"
}
variable "database_name" {
  type    = string
  default = "bitcomputer"
}
variable "availability_type" {
  type    = string
  default = "REGIONAL"
  validation {
    condition     = contains(["REGIONAL", "ZONAL"], var.availability_type)
    error_message = "SQL availability는 REGIONAL 또는 ZONAL이어야 합니다."
  }
}
variable "secondary_zone" {
  type    = string
  default = null
  validation {
    condition     = var.secondary_zone == null ? true : can(regex("^${var.region}-[a-z]$", var.secondary_zone)) && var.secondary_zone != var.zone
    error_message = "secondary_zone은 같은 region의 다른 zone이어야 합니다."
  }
}
variable "primary_zone" {
  type    = string
  default = null
  validation {
    condition = var.primary_zone == null ? true : (
      can(regex("^${var.region}-[a-z]$", var.primary_zone)) &&
      (var.availability_type != "REGIONAL" || var.primary_zone != coalesce(var.secondary_zone, var.zone == "${var.region}-a" ? "${var.region}-b" : "${var.region}-a"))
    )
    error_message = "SQL primary는 같은 리전에 있어야 하고 HA secondary와 달라야 합니다."
  }
}

variable "transaction_log_retention_days" {
  description = "AWS failback DMS가 읽을 Cloud SQL transaction log 보존 기간"
  type        = number
  default     = 7
  validation {
    condition     = var.transaction_log_retention_days >= 1 && var.transaction_log_retention_days <= 7
    error_message = "transaction log 보존 기간은 1~7일이어야 합니다."
  }
}

variable "binlog_expire_logs_seconds" {
  description = "MySQL binlog 보존 시간. transaction log 보존 기간과 같은 7일이 기본입니다."
  type        = number
  default     = 604800
  validation {
    condition     = var.binlog_expire_logs_seconds >= 86400
    error_message = "failback을 위해 binlog를 최소 1일 보존해야 합니다."
  }
}
