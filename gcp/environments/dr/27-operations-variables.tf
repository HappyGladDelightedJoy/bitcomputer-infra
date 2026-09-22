variable "bastion_iam_profile" {
  type        = string
  default     = "create"
  description = "After creating GKE and granting explicit Kubernetes RBAC, select operations."
  validation {
    condition     = contains(["create", "operations"], var.bastion_iam_profile)
    error_message = "bastion_iam_profile must be create or operations."
  }
}

variable "bastion_enabled" {
  type        = bool
  default     = false
  description = "엄격한 Pilot Light에서는 false, DR activation에서 true."
}

variable "edge_enabled" {
  type        = bool
  default     = false
  description = "HTTPS edge 기반은 DR activation에서만 생성합니다."
  validation {
    condition     = !var.edge_enabled || (var.bastion_enabled && var.service_domain != null)
    error_message = "edge_enabled=true에는 bastion_enabled=true와 service_domain이 필요합니다."
  }
}

variable "certificate_enabled" {
  type        = bool
  default     = false
  description = "GKE/ALB 없이 DNS 인증·인증서만 사전 준비합니다."
  validation {
    condition     = !var.certificate_enabled || var.service_domain != null
    error_message = "인증서 사전 준비에는 service_domain이 필요합니다."
  }
}

variable "waf_preview" {
  type        = bool
  default     = true
  description = "SQLi/XSS preview; set false after checking representative requests."
}

variable "waf_sensitivity" {
  type    = number
  default = 1
  validation {
    condition     = contains([1, 2, 3, 4], var.waf_sensitivity)
    error_message = "waf_sensitivity must be 1, 2, 3 or 4."
  }
}
