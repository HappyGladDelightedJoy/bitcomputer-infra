variable "project_id" { type = string }
variable "name" { type = string }
variable "region" { type = string }
variable "zone" { type = string }
variable "network" { type = string }
variable "psa_range_name" { type = string }
variable "enabled" {
  type    = bool
  default = false
}
variable "memory_gb" {
  type    = number
  default = 1
  validation {
    condition     = var.memory_gb >= 1 && var.memory_gb <= 300 && floor(var.memory_gb) == var.memory_gb
    error_message = "Redis 용량은 1~300 GiB 정수여야 합니다."
  }
}
variable "tls_enabled" {
  type    = bool
  default = true
}
variable "tier" {
  type    = string
  default = "STANDARD_HA"
  validation {
    condition     = contains(["STANDARD_HA", "BASIC"], var.tier)
    error_message = "Redis tier는 STANDARD_HA 또는 BASIC이어야 합니다."
  }
}
variable "primary_zone" {
  type    = string
  default = null
}
variable "secondary_zone" {
  type    = string
  default = null
}
