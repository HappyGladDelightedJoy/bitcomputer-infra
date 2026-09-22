variable "project_id" { type = string }
variable "name" { type = string }
variable "region" { type = string }
variable "network" { type = string }
variable "enabled" {
  type    = bool
  default = false
}
variable "desired_state" {
  type    = string
  default = "NOT_STARTED"
  validation {
    condition     = contains(["NOT_STARTED", "RUNNING"], var.desired_state)
    error_message = "DMS desired_state는 NOT_STARTED 또는 RUNNING이어야 합니다."
  }
}
variable "source_database" {
  type = object({
    host           = string
    port           = optional(number, 3306)
    username       = string
    ca_certificate = string
  })
  default = null
  validation {
    condition = !var.enabled || (
      var.source_database != null &&
      can(cidrnetmask("${var.source_database.host}/32")) &&
      can(regex("^(10[.]|172[.](1[6-9]|2[0-9]|3[01])[.]|192[.]168[.])", var.source_database.host)) &&
      var.source_database.port >= 1 && var.source_database.port <= 65535 &&
      length(var.source_database.username) > 0 &&
      strcontains(var.source_database.ca_certificate, "BEGIN CERTIFICATE")
    )
    error_message = "DMS source는 VPN으로 도달하는 RFC1918 주소, 계정, 포트와 CA 인증서가 필요합니다."
  }
}
variable "source_password" {
  type      = string
  sensitive = true
  default   = null
  validation {
    condition     = !var.enabled || try(length(var.source_password) >= 16 && length(var.source_password) <= 128, false)
    error_message = "DMS source 비밀번호는 16~128자 sensitive 값이어야 합니다."
  }
}
variable "source_client_certificate" {
  type      = string
  sensitive = true
  default   = null
  validation {
    condition     = (var.source_client_certificate == null) == (var.source_client_key == null)
    error_message = "client certificate와 key는 함께 제공해야 합니다."
  }
}
variable "source_client_key" {
  type      = string
  sensitive = true
  default   = null
}
variable "destination_instance_name" {
  type    = string
  default = null
  validation {
    condition     = !var.enabled || try(length(var.destination_instance_name) > 0, false)
    error_message = "DMS에는 기존 Cloud SQL destination instance가 필요합니다."
  }
}
variable "databases" {
  type    = set(string)
  default = ["bitcomputer"]
  validation {
    condition     = length(var.databases) > 0 && alltrue([for name in var.databases : can(regex("^[A-Za-z0-9_]+$", name))])
    error_message = "마이그레이션 DB 이름은 영문자·숫자·밑줄만 사용할 수 있습니다."
  }
}
