variable "project_id" { type = string }
variable "name" { type = string }
variable "region" { type = string }
variable "app_cidr" {
  type    = string
  default = "10.80.0.0/20"
}
variable "pod_cidr" {
  type    = string
  default = "10.84.0.0/14"
}
variable "service_cidr" {
  type    = string
  default = "10.88.0.0/20"
}
variable "psa_cidr" {
  type    = string
  default = "10.90.0.0/16"
}
variable "master_cidr" {
  type    = string
  default = "172.20.0.0/28"
  validation {
    condition     = can(cidrnetmask(var.master_cidr)) && endswith(var.master_cidr, "/28")
    error_message = "GKE 제어 영역은 IPv4 /28이어야 합니다."
  }
}
variable "aws_cidrs" {
  type    = list(string)
  default = []
}
variable "gateway_backend_ports" {
  type        = list(string)
  default     = ["80", "443", "3000", "8080"]
  description = "global external GKE Gateway backend/health check 포트."
  validation {
    condition     = alltrue([for p in var.gateway_backend_ports : try(tonumber(p) >= 1 && tonumber(p) <= 65535, false)])
    error_message = "Gateway backend 포트는 1~65535여야 합니다."
  }
}
