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
