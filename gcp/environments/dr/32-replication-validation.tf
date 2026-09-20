# 기존 primary를 보존한 채 외부 복제를 검증할 때만 사용합니다.
module "replication_validation" {
  count                 = var.replication_validation_source == null ? 0 : 1
  source                = "../../modules/30-data"
  project_id            = var.project_id
  name                  = "${var.name}-cdc"
  region                = var.region
  zone                  = var.zone
  secondary_zone        = var.secondary_zone
  network               = module.network.network
  psa_range_name        = module.network.psa_range_name
  client_cidrs          = []
  sql_enabled           = true
  sql_role              = "replica"
  database_name         = "emrreplicationpoc"
  sql_tier              = var.sql_tier
  sql_availability_type = "REGIONAL"
  external_source       = var.replication_validation_source
  replication_password  = var.replication_validation_password
  depends_on            = [module.network, module.vpn]
}

variable "replication_validation_source" {
  type = object({
    host             = string
    username         = string
    port             = optional(number, 3306)
    database_version = optional(string, "MYSQL_8_4")
    ca_certificate   = string
  })
  default     = null
  description = "별도 검증 복제본의 source. 기존 앱 DB/handoff는 바뀌지 않습니다."
  validation {
    condition     = var.replication_validation_source == null || var.vpn_enabled
    error_message = "외부 복제 검증에는 VPN이 필요합니다."
  }
}
variable "replication_validation_password" {
  type      = string
  sensitive = true
  default   = null
}
variable "replication_validation_observer_password" {
  type      = string
  sensitive = true
  default   = null
  validation {
    condition     = var.replication_validation_source == null || try(length(var.replication_validation_observer_password) >= 16, false)
    error_message = "검증 복제본 root 비밀번호를 별도 sensitive 입력으로 제공하세요."
  }
}
resource "google_sql_user" "replication_validation_root" {
  count           = var.replication_validation_source == null ? 0 : 1
  project         = var.project_id
  instance        = module.replication_validation[0].sql.instance_name
  name            = "root"
  host            = "%"
  password        = var.replication_validation_observer_password
  deletion_policy = "ABANDON"
}
output "replication_validation" {
  value = var.replication_validation_source == null ? null : {
    project_id  = var.project_id
    source_name = "${var.name}-cdc-external-source"
    replica     = module.replication_validation[0].sql
    database    = "emrreplicationpoc"
    source_host = var.replication_validation_source.host
    source_port = var.replication_validation_source.port
    source_user = var.replication_validation_source.username
  }
}
