variable "enable_gcp_failback_dms" {
  description = "GCP Cloud SQL→AWS RDS full-load-and-cdc 작업을 생성합니다. 작업은 자동 시작하지 않습니다."
  type        = bool
  default     = false
  validation {
    condition     = !var.enable_gcp_failback_dms || var.enable_gcp_vpn
    error_message = "GCP failback DMS는 HA VPN 경로가 활성화돼야 합니다."
  }
}

variable "prepare_gcp_failback" {
  description = "RDS local_infile과 DMS 형식 target secret metadata를 먼저 준비합니다."
  type        = bool
  default     = false
  validation {
    condition     = var.prepare_gcp_failback || !var.enable_gcp_failback_dms
    error_message = "DMS를 켜기 전에 prepare_gcp_failback=true로 target secret과 RDS parameter를 준비해야 합니다."
  }
}

variable "gcp_failback_source_secret_arn" {
  description = "Cloud SQL source 접속 정보를 담은 AWS Secrets Manager ARN."
  type        = string
  default     = null
  sensitive   = true
}

variable "gcp_failback_source_certificate_arn" {
  description = "AWS DMS에 import한 Cloud SQL server CA certificate ARN. null이면 TLS require를 사용합니다."
  type        = string
  default     = null
}

variable "gcp_failback_dms_instance_class" {
  type    = string
  default = "dms.t3.medium"
}

variable "gcp_failback_dms_allocated_storage" {
  type    = number
  default = 50
}
