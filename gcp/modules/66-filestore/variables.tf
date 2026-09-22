variable "project_id" { type = string }
variable "name" { type = string }
variable "region" { type = string }
variable "zone" { type = string }
variable "network" { type = string }
variable "psa_range_name" { type = string }
variable "client_cidrs" { type = list(string) }
variable "admin_cidr" {
  type    = string
  default = null
  validation {
    condition     = !var.enabled || (var.admin_cidr == null ? false : can(cidrnetmask(var.admin_cidr)) && endswith(var.admin_cidr, "/32"))
    error_message = "Filestore에는 초기 관리자 Bastion IPv4 /32가 필요합니다."
  }
}
variable "enabled" {
  type    = bool
  default = false
}
variable "tier" {
  type    = string
  default = "REGIONAL"
  validation {
    condition     = contains(["REGIONAL", "BASIC_HDD", "BASIC_SSD"], var.tier)
    error_message = "Filestore tier는 REGIONAL/BASIC_HDD/BASIC_SSD를 지원합니다."
  }
}
variable "capacity_gb" {
  type    = number
  default = 1024
  validation {
    condition = var.tier == "REGIONAL" ? (
      (var.capacity_gb >= 1024 && var.capacity_gb <= 9984 && var.capacity_gb % 256 == 0) ||
      (var.capacity_gb >= 10240 && var.capacity_gb <= 102400 && var.capacity_gb % 2560 == 0)
    ) : (var.capacity_gb >= (var.tier == "BASIC_SSD" ? 2560 : 1024) && var.capacity_gb <= 64512 && floor(var.capacity_gb) == var.capacity_gb)
    error_message = "REGIONAL 또는 Basic tier의 지원 용량을 입력하세요."
  }
}
