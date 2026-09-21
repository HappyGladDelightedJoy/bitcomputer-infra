variable "bastion_iam_profile" {
  type        = string
  default     = "create"
  description = "After creating GKE and granting explicit Kubernetes RBAC, select operations."
  validation {
    condition     = contains(["create", "operations"], var.bastion_iam_profile)
    error_message = "bastion_iam_profile must be create or operations."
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
