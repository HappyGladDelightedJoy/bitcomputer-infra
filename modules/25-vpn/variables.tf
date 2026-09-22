variable "name_prefix" { type = string }
variable "common_tags" { type = map(string) }
variable "vpc_id" { type = string }
variable "enabled" {
  type    = bool
  default = false
}
variable "amazon_side_asn" {
  type    = number
  default = 64512
  validation {
    condition     = var.amazon_side_asn >= 64512 && var.amazon_side_asn <= 65534 && var.amazon_side_asn != var.peer_asn
    error_message = "AWS와 GCP는 서로 다른 16-bit 사설 ASN을 사용합니다."
  }
}
variable "peer_asn" {
  type    = number
  default = 64514
  validation {
    condition     = var.peer_asn >= 64512 && var.peer_asn <= 65534
    error_message = "GCP router ASN은 16-bit 사설 ASN이어야 합니다."
  }
}
variable "peer_interfaces" {
  type    = map(string)
  default = {}
  validation {
    condition = !var.enabled || (
      toset(keys(var.peer_interfaces)) == toset(["0", "1"]) &&
      length(distinct(values(var.peer_interfaces))) == 2 &&
      alltrue([for ip in values(var.peer_interfaces) : can(cidrnetmask("${ip}/32"))])
    )
    error_message = "GCP HA gateway의 두 interface(0,1) IPv4가 필요합니다."
  }
}
variable "route_table_ids" {
  type    = map(string)
  default = {}
  validation {
    condition     = !var.enabled || length(var.route_table_ids) > 0
    error_message = "VPN 반환 경로를 만들 private route table이 필요합니다."
  }
}
variable "remote_cidrs" {
  type    = set(string)
  default = []
  validation {
    condition = (!var.enabled || length(var.remote_cidrs) > 0) && alltrue([for c in var.remote_cidrs :
      can(cidrnetmask(c)) && try(
        (startswith(c, "10.") && tonumber(split("/", c)[1]) >= 8) ||
        (can(regex("^172[.](1[6-9]|2[0-9]|3[01])[.]", c)) && tonumber(split("/", c)[1]) >= 12) ||
      (startswith(c, "192.168.") && tonumber(split("/", c)[1]) >= 16), false)
    ])
    error_message = "반환 경로는 RFC1918 IPv4 범위만 허용합니다. 기본 인터넷 경로는 금지합니다."
  }
}
variable "tunnel_inside_cidrs" {
  type = map(string)
  default = {
    "gcp-0-tunnel-1" = "169.254.21.0/30"
    "gcp-0-tunnel-2" = "169.254.22.0/30"
    "gcp-1-tunnel-1" = "169.254.23.0/30"
    "gcp-1-tunnel-2" = "169.254.24.0/30"
  }
  validation {
    condition = (
      toset(keys(var.tunnel_inside_cidrs)) == toset(["gcp-0-tunnel-1", "gcp-0-tunnel-2", "gcp-1-tunnel-1", "gcp-1-tunnel-2"]) &&
      length(distinct(values(var.tunnel_inside_cidrs))) == 4 && alltrue([for c in values(var.tunnel_inside_cidrs) :
        startswith(c, "169.254.") && endswith(c, "/30") && can(cidrnetmask(c)) &&
        try(c == "${cidrhost(c, 0)}/30", false) &&
        !contains(["169.254.0.0/30", "169.254.1.0/30", "169.254.2.0/30", "169.254.3.0/30", "169.254.4.0/30", "169.254.5.0/30", "169.254.169.252/30"], c)
      ])
    )
    error_message = "터널 네 개에 서로 다른 정렬된 link-local /30이 필요합니다. AWS 예약 범위는 사용할 수 없습니다."
  }
}
variable "shared_secrets" {
  type      = map(string)
  sensitive = true
  default   = {}
  validation {
    condition = !var.enabled || (toset(keys(var.shared_secrets)) == toset(keys(var.tunnel_inside_cidrs)) &&
    alltrue([for s in values(var.shared_secrets) : can(regex("^[A-Za-z1-9][A-Za-z0-9._]{15,63}$", s))]))
    error_message = "각 터널 PSK는 16~64자이며 영숫자/점/밑줄을 사용하고 0으로 시작할 수 없습니다."
  }
}
