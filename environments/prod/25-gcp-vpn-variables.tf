variable "enable_gcp_vpn" {
  type    = bool
  default = false
}
variable "gcp_vpn_interfaces" {
  type    = map(string)
  default = {}
}
variable "gcp_router_asn" {
  type    = number
  default = 64514
}
variable "aws_vpn_asn" {
  type    = number
  default = 64512
}
variable "gcp_replication_cidrs" {
  type        = set(string)
  default     = []
  description = "Cloud SQL PSA 등 복제 source 범위. RDS 3306과 data 반환 경로에만 사용합니다."
}
variable "gcp_vpn_shared_secrets" {
  type      = map(string)
  sensitive = true
  default   = {}
}
