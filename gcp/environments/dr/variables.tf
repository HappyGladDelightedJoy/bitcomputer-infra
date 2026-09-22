variable "project_name" {
  type    = string
  default = "emr-platform"
  validation {
    condition     = can(regex("^[a-z][a-z0-9_-]{0,62}$", var.project_name))
    error_message = "project_name은 GCP label 형식이어야 합니다."
  }
}
variable "team" {
  type    = string
  default = "aws4"
  validation {
    condition     = can(regex("^[a-z][a-z0-9_-]{0,62}$", var.team))
    error_message = "team은 GCP label 형식이어야 합니다."
  }
}
variable "project_id" {
  type        = string
  description = "bootstrap을 적용한 GCP 프로젝트 ID."
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.project_id))
    error_message = "유효한 프로젝트 ID가 필요합니다."
  }
}
variable "name" {
  type    = string
  default = "emr-platform-dr"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,20}[a-z0-9]$", var.name))
    error_message = "이름은 소문자/숫자/하이픈 4~22자로 입력하세요."
  }
}
variable "region" {
  type    = string
  default = "asia-northeast3"
}
variable "zone" {
  type    = string
  default = "asia-northeast3-a"
  validation {
    condition     = startswith(var.zone, "${var.region}-")
    error_message = "Bastion/Filestore zone은 선택한 region에 속해야 합니다."
  }
}
variable "cluster_name" {
  type    = string
  default = "emr-platform-dr"
}
variable "bastion_image" {
  type        = string
  description = "검증된 도구가 설치된 immutable custom image self-link; family는 금지합니다."
  validation {
    condition     = can(regex("^(https://www.googleapis.com/compute/v1/)?projects/[a-z][a-z0-9-]+/global/images/[a-z][a-z0-9-]*$", var.bastion_image))
    error_message = "Bastion은 image family가 아닌 고정 custom image self-link가 필요합니다."
  }
}
variable "bastion_machine_type" {
  type    = string
  default = "e2-small"
}
variable "operator_members" {
  type        = set(string)
  description = "IAP/OS Login 운영자 IAM user 또는 group."
  validation {
    condition     = length(var.operator_members) > 0 && alltrue([for m in var.operator_members : can(regex("^(user|group):[^@ ]+@[^@ ]+$", m))])
    error_message = "최소 하나의 명시적 user:/group: 운영자를 지정하세요."
  }
}
variable "tools_bucket_name" {
  type    = string
  default = null
}
variable "app_bucket_name" {
  type    = string
  default = null
}
variable "repository_names" {
  type    = object({ images = string, mirror = string, charts = string })
  default = { images = "emr-images", mirror = "emr-mirror", charts = "emr-charts" }
}
variable "enable_workload_identity_bindings" {
  type        = bool
  default     = false
  description = "GKE workload pool 생성 확인 후에만 true로 바꿉니다."
}
variable "eso_kubernetes_service_account" {
  type    = string
  default = "external-secrets/external-secrets"
  validation {
    condition     = can(regex("^[a-z0-9-]+/[a-z0-9-]+$", var.eso_kubernetes_service_account))
    error_message = "KSA는 namespace/service-account 형식이어야 합니다."
  }
}
variable "app_kubernetes_service_account" {
  type    = string
  default = "bitcomputer/bitcomputer"
  validation {
    condition     = can(regex("^[a-z0-9-]+/[a-z0-9-]+$", var.app_kubernetes_service_account))
    error_message = "KSA는 namespace/service-account 형식이어야 합니다."
  }
}
variable "vpn_enabled" {
  type    = bool
  default = false
}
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
variable "sql_enabled" {
  type    = bool
  default = false
}
variable "sql_create_database" {
  type        = bool
  default     = false
  description = "독립 PoC용 DB 생성 스위치. DMS destination은 비어 있어야 하므로 운영 DR에서는 false입니다."
  validation {
    condition     = !var.dms_enabled || !var.sql_create_database
    error_message = "DMS destination에는 사용자 DB를 미리 만들 수 없습니다."
  }
}
variable "sql_tier" {
  type    = string
  default = "db-custom-2-7680"
}
variable "database_name" {
  type    = string
  default = "bitcomputer"
}
variable "external_source" {
  type = object({
    host           = string
    port           = optional(number, 3306)
    username       = string
    ca_certificate = string
  })
  default     = null
  description = "VPN으로 도달하는 AWS RDS MySQL DMS source. 인증서는 TLS 서버 검증에 사용합니다."
  validation {
    condition = var.external_source == null ? true : (
      can(cidrnetmask("${var.external_source.host}/32")) &&
      can(regex("^(10[.]|172[.](1[6-9]|2[0-9]|3[01])[.]|192[.]168[.])", var.external_source.host)) &&
      var.external_source.port >= 1 && var.external_source.port <= 65535 &&
      length(var.external_source.username) > 0 &&
      length(var.external_source.ca_certificate) > 0
    )
    error_message = "DMS source는 VPN으로 도달하는 RFC1918 IPv4, 계정, 포트와 CA 인증서가 필요합니다."
  }
}
variable "sql_transaction_log_retention_days" {
  type        = number
  default     = 7
  description = "Failback 역복제를 위한 Cloud SQL transaction log 보존 일수."
}
variable "sql_binlog_expire_logs_seconds" {
  type        = number
  default     = 604800
  description = "Failback 역복제를 위한 MySQL binlog 보존 초."
}
variable "dms_enabled" {
  type    = bool
  default = false
  validation {
    condition     = !var.dms_enabled || (var.sql_enabled && var.vpn_enabled && var.external_source != null && length(var.tunnels) > 0)
    error_message = "DMS는 Cloud SQL, VPN tunnel 및 external_source가 준비된 경우에만 활성화할 수 있습니다."
  }
}
variable "dms_lifecycle_phase" {
  type        = string
  default     = "PREPARED"
  description = "PREPARED는 독립 destination과 미시작 job, REPLICATING은 DMS read replica와 실행 중 job, PROMOTED는 승격된 primary를 뜻합니다."
  validation {
    condition     = contains(["PREPARED", "REPLICATING", "PROMOTED"], var.dms_lifecycle_phase)
    error_message = "dms_lifecycle_phase는 PREPARED, REPLICATING 또는 PROMOTED여야 합니다."
  }
  validation {
    condition = var.dms_lifecycle_phase == "PREPARED" || (
      var.sql_enabled && !var.sql_create_database && var.dms_enabled && var.dms_connectivity_verified
    )
    error_message = "REPLICATING/PROMOTED 전에는 빈 Cloud SQL destination, DMS 및 검증된 연결이 필요합니다."
  }
}
variable "dms_connectivity_verified" {
  type        = bool
  default     = false
  description = "HA VPN/BGP, RDS SG·binlog·계정·TLS 및 DMS connectivity test 완료 승인값입니다."
}
variable "replication_password" {
  type        = string
  sensitive   = true
  default     = null
  description = "DMS source 비밀번호. 암호화된 GCS state에도 값이 저장되므로 접근을 제한합니다."
  validation {
    condition     = !var.dms_enabled || try(length(var.replication_password) >= 16 && length(var.replication_password) <= 128, false)
    error_message = "DMS 활성화 시 16~128자의 sensitive replication_password가 필요합니다."
  }
}
variable "replication_client_certificate" {
  type      = string
  sensitive = true
  default   = null
}
variable "replication_client_key" {
  type      = string
  sensitive = true
  default   = null
}

check "replication_client_identity_pair" {
  assert {
    condition     = (var.replication_client_certificate == null) == (var.replication_client_key == null)
    error_message = "DMS client certificate와 private key는 함께 설정하거나 모두 생략해야 합니다."
  }
}
variable "redis_enabled" {
  type    = bool
  default = false
}
variable "redis_memory_gb" {
  type    = number
  default = 1
  validation {
    condition     = var.redis_memory_gb >= 1 && var.redis_memory_gb <= 300 && floor(var.redis_memory_gb) == var.redis_memory_gb
    error_message = "Redis 용량은 1~300 GiB 정수여야 합니다."
  }
}
variable "redis_tls_enabled" {
  type        = bool
  default     = true
  description = "true이면 Redis 클라이언트 CA/TLS 구성이 필요합니다."
}
variable "filestore_enabled" {
  type    = bool
  default = false
}
variable "filestore_tier" {
  type    = string
  default = "REGIONAL"
  validation {
    condition     = contains(["REGIONAL", "BASIC_HDD", "BASIC_SSD"], var.filestore_tier)
    error_message = "Filestore tier는 REGIONAL/BASIC_HDD/BASIC_SSD를 지원합니다."
  }
}
variable "filestore_capacity_gb" {
  type    = number
  default = 1024
  validation {
    condition = var.filestore_tier == "REGIONAL" ? (
      (var.filestore_capacity_gb >= 1024 && var.filestore_capacity_gb <= 9984 && var.filestore_capacity_gb % 256 == 0) ||
      (var.filestore_capacity_gb >= 10240 && var.filestore_capacity_gb <= 102400 && var.filestore_capacity_gb % 2560 == 0)
    ) : (var.filestore_capacity_gb >= (var.filestore_tier == "BASIC_SSD" ? 2560 : 1024) && var.filestore_capacity_gb <= 64512 && floor(var.filestore_capacity_gb) == var.filestore_capacity_gb)
    error_message = "REGIONAL: 1024~9984 GiB/256 단위 또는 10240~102400 GiB/2560 단위. Basic: HDD 1024/SSD 2560 이상, 최대 64512 GiB 정수."
  }
}
variable "router_asn" {
  type    = number
  default = 64514
  validation {
    condition     = (var.router_asn >= 64512 && var.router_asn <= 65534) || (var.router_asn >= 4200000000 && var.router_asn <= 4294967294)
    error_message = "GCP router ASN은 사설 ASN이어야 합니다."
  }
}
variable "peer_interfaces" {
  type        = map(string)
  default     = {}
  description = "AWS 외부 tunnel IP: 2개(0,1) 또는 4개(0,1,2,3)."
  validation {
    condition = length(var.peer_interfaces) == 0 || (
      contains([2, 4], length(var.peer_interfaces)) &&
      alltrue([for i in range(length(var.peer_interfaces)) : contains(keys(var.peer_interfaces), tostring(i))]) &&
      alltrue([for ip in values(var.peer_interfaces) : can(cidrnetmask("${ip}/32"))]) &&
      length(distinct(values(var.peer_interfaces))) == length(var.peer_interfaces)
    )
    error_message = "AWS 외부 endpoint는 중복 없는 2개/4개 IPv4와 연속 interface ID가 필요합니다."
  }
}
variable "tunnels" {
  type = map(object({
    gateway_interface = number
    peer_interface    = number
    local_bgp_ip      = string
    peer_bgp_ip       = string
    bgp_cidr          = string
    peer_asn          = number
  }))
  default = {}
  validation {
    condition = length(var.tunnels) == 0 || (
      var.vpn_enabled && length(var.aws_cidrs) > 0 &&
      length(var.tunnels) == length(var.peer_interfaces) &&
      contains([2, 4], length(var.tunnels)) &&
      length(distinct([for t in values(var.tunnels) : t.gateway_interface])) == 2 &&
      length(distinct([for t in values(var.tunnels) : t.peer_interface])) == length(var.tunnels) &&
      length(distinct([for t in values(var.tunnels) : t.bgp_cidr])) == length(var.tunnels) &&
      alltrue([for t in values(var.tunnels) :
        contains([0, 1], t.gateway_interface) &&
        contains(keys(var.peer_interfaces), tostring(t.peer_interface)) &&
        startswith(t.bgp_cidr, "169.254.") && endswith(t.bgp_cidr, "/30") &&
        try(contains([cidrhost(t.bgp_cidr, 1), cidrhost(t.bgp_cidr, 2)], t.local_bgp_ip) &&
        contains([cidrhost(t.bgp_cidr, 1), cidrhost(t.bgp_cidr, 2)], t.peer_bgp_ip), false) &&
        t.local_bgp_ip != t.peer_bgp_ip && t.peer_asn != var.router_asn &&
        ((t.peer_asn >= 64512 && t.peer_asn <= 65534) || (t.peer_asn >= 4200000000 && t.peer_asn <= 4294967294))
      ])
    )
    error_message = "VPN은 enabled, AWS CIDR, 2개/4개 endpoint 대응, 양 GCP interface, 중복 없는 /30 BGP 및 서로 다른 사설 ASN이 필요합니다."
  }
}
variable "shared_secrets" {
  type      = map(string)
  sensitive = true
  default   = {}
  validation {
    condition     = alltrue([for k in keys(var.tunnels) : try(length(var.shared_secrets[k]) >= 16, false)])
    error_message = "각 tunnel에 별도 sensitive shared secret(16자 이상)을 제공하세요."
  }
}
