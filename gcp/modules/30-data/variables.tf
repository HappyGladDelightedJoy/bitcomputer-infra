variable "project_id" { type = string }
variable "name" { type = string }
variable "region" { type = string }
variable "zone" { type = string }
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
    condition     = var.external_source == null || try(length(var.replication_password) > 0, false)
    error_message = "외부 복제에는 sensitive replication_password가 필요합니다."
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
  default = "BASIC_HDD"
  validation {
    condition     = contains(["BASIC_HDD", "BASIC_SSD"], var.filestore_tier)
    error_message = "이 모듈은 BASIC_HDD/BASIC_SSD를 지원합니다."
  }
}
variable "filestore_capacity_gb" {
  type    = number
  default = 1024
  validation {
    condition     = var.filestore_capacity_gb >= (var.filestore_tier == "BASIC_SSD" ? 2560 : 1024) && var.filestore_capacity_gb <= 64512 && floor(var.filestore_capacity_gb) == var.filestore_capacity_gb
    error_message = "지원 용량은 HDD 최소 1024 GiB, SSD 최소 2560 GiB, 최대 63 TiB입니다."
  }
}
