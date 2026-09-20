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
variable "client_cidrs" { type = list(string) }
variable "filestore_admin_cidr" {
  type        = string
  default     = null
  description = "초기 POSIX 권한 설정용 예약 Bastion IPv4 /32."
  validation {
    condition     = !var.filestore_enabled || (var.filestore_admin_cidr == null ? false : can(cidrnetmask(var.filestore_admin_cidr)) && endswith(var.filestore_admin_cidr, "/32"))
    error_message = "Filestore에는 초기 관리자 Bastion IPv4 /32가 필요합니다."
  }
}
variable "sql_enabled" {
  type    = bool
  default = false
}
variable "sql_role" {
  type    = string
  default = "primary"
  validation {
    condition     = contains(["primary", "replica"], var.sql_role) && (var.sql_role != "replica" || (var.sql_enabled && var.external_source != null))
    error_message = "sql_role은 primary/replica이며 replica는 SQL 및 external_source 설정이 필요합니다."
  }
}
variable "sql_tier" {
  type    = string
  default = "db-custom-2-7680"
}
variable "database_name" {
  type    = string
  default = "bitcomputer"
}
variable "external_source" {
  type = object({
    host             = string
    port             = optional(number, 3306)
    username         = string
    database_version = optional(string, "MYSQL_8_0")
    dump_file_path   = optional(string)
    ca_certificate   = optional(string)
  })
  default     = null
  description = "AWS source 구성. 승격 후에도 source를 유지합니다. 값 변경은 교체될 수 있습니다."
  validation {
    condition = var.external_source == null ? true : (
      var.sql_enabled &&
      can(cidrnetmask("${var.external_source.host}/32")) &&
      can(regex("^(10[.]|172[.](1[6-9]|2[0-9]|3[01])[.]|192[.]168[.])", var.external_source.host)) &&
      contains(["MYSQL_8_0", "MYSQL_8_4"], var.external_source.database_version) &&
      var.external_source.port >= 1 && var.external_source.port <= 65535 &&
      length(var.external_source.username) > 0 &&
      (var.external_source.dump_file_path == null ? true : startswith(var.external_source.dump_file_path, "gs://"))
    )
    error_message = "외부 source는 SQL 활성화, VPN으로 도달하는 RFC1918 IPv4, MySQL 8.0/8.4 및 올바른 포트가 필요합니다."
  }
}
variable "replication_password" {
  type        = string
  sensitive   = true
  default     = null
  description = "Terraform state에 저장됩니다. 출력하지 않습니다."
  validation {
    condition     = var.external_source == null || try(length(var.replication_password) > 0 && length(var.replication_password) <= 32, false)
    error_message = "외부 복제에는 1~32자의 sensitive replication_password가 필요합니다."
  }
}
variable "replication_client_certificate" {
  type      = string
  sensitive = true
  default   = null
}
variable "replication_client_key" {
  type      = string
  sensitive = true
  default   = null
}
variable "redis_enabled" {
  type    = bool
  default = false
}
variable "redis_memory_gb" {
  type    = number
  default = 1
  validation {
    condition     = var.redis_memory_gb >= 1 && var.redis_memory_gb <= 300 && floor(var.redis_memory_gb) == var.redis_memory_gb
    error_message = "Redis 용량은 1~300 GiB 정수여야 합니다."
  }
}
variable "redis_tls_enabled" {
  type        = bool
  default     = true
  description = "true이면 Redis 클라이언트 CA/TLS 구성이 필요합니다."
}
variable "filestore_enabled" {
  type    = bool
  default = false
}
variable "filestore_tier" {
  type    = string
  default = "REGIONAL"
  validation {
    condition     = contains(["REGIONAL", "BASIC_HDD", "BASIC_SSD"], var.filestore_tier)
    error_message = "Filestore tier는 REGIONAL/BASIC_HDD/BASIC_SSD를 지원합니다."
  }
}
variable "filestore_capacity_gb" {
  type    = number
  default = 1024
  validation {
    condition = var.filestore_tier == "REGIONAL" ? (
      (var.filestore_capacity_gb >= 1024 && var.filestore_capacity_gb <= 9984 && var.filestore_capacity_gb % 256 == 0) ||
      (var.filestore_capacity_gb >= 10240 && var.filestore_capacity_gb <= 102400 && var.filestore_capacity_gb % 2560 == 0)
    ) : (var.filestore_capacity_gb >= (var.filestore_tier == "BASIC_SSD" ? 2560 : 1024) && var.filestore_capacity_gb <= 64512 && floor(var.filestore_capacity_gb) == var.filestore_capacity_gb)
    error_message = "REGIONAL: 1024~9984 GiB/256 단위 또는 10240~102400 GiB/2560 단위. Basic: HDD 1024/SSD 2560 이상, 최대 64512 GiB 정수."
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
variable "redis_primary_zone" {
  type        = string
  default     = null
  description = "기존 자동 선택 Redis zone을 보존할 때 지정합니다. null이면 zone을 사용합니다."
  validation {
    condition = var.redis_primary_zone == null ? true : (
      can(regex("^${var.region}-[a-z]$", var.redis_primary_zone)) &&
      (var.redis_tier != "STANDARD_HA" || var.redis_primary_zone != local.secondary_zone)
    )
    error_message = "Redis primary는 같은 리전에 있어야 하고 HA secondary와 달라야 합니다."
  }
}
variable "sql_primary_zone" {
  type        = string
  default     = null
  description = "기존 자동 선택 SQL zone을 보존할 때 지정합니다. null이면 zone을 사용합니다."
  validation {
    condition = var.sql_primary_zone == null ? true : (
      can(regex("^${var.region}-[a-z]$", var.sql_primary_zone)) &&
      (var.sql_availability_type != "REGIONAL" || var.sql_primary_zone != local.secondary_zone)
    )
    error_message = "SQL primary는 같은 리전에 있어야 하고 HA secondary와 달라야 합니다."
  }
}
