variable "project_id" { type = string }
variable "name" { type = string }
variable "region" { type = string }
variable "network" { type = string }
variable "enabled" {
  type    = bool
  default = false
}
variable "router_asn" {
  type    = number
  default = 64514
  validation {
    condition     = (var.router_asn >= 64512 && var.router_asn <= 65534) || (var.router_asn >= 4200000000 && var.router_asn <= 4294967294)
    error_message = "GCP router ASN은 사설 ASN이어야 합니다."
  }
}
variable "advertised_cidrs" {
  type = list(string)
  validation {
    condition     = length(var.advertised_cidrs) > 0 && alltrue([for c in var.advertised_cidrs : can(cidrnetmask(c)) && !endswith(c, "/0")])
    error_message = "광고 CIDR은 유효한 IPv4여야 하며 기본 경로를 광고할 수 없습니다."
  }
}
variable "aws_cidrs" {
  type    = list(string)
  default = []
  validation {
    condition     = alltrue([for c in var.aws_cidrs : can(cidrnetmask(c)) && !endswith(c, "/0")])
    error_message = "AWS import 허용 목록에 기본 경로는 사용할 수 없습니다."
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
      var.enabled && length(var.aws_cidrs) > 0 &&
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

