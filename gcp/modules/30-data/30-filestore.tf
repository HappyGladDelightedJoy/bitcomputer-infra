locals {
  filestore_admin_ip     = try(cidrhost(var.filestore_admin_cidr, 0), "0.0.0.0")
  filestore_admin_number = sum([for i, octet in split(".", local.filestore_admin_ip) : tonumber(octet) * pow(256, 3 - i)])
  filestore_client_networks = [for c in var.client_cidrs : {
    cidr           = c
    prefix         = tonumber(split("/", c)[1])
    first          = sum([for i, octet in split(".", cidrhost(c, 0)) : tonumber(octet) * pow(256, 3 - i)])
    contains_admin = cidrhost("${local.filestore_admin_ip}/${split("/", c)[1]}", 0) == cidrhost(c, 0)
  }]
  # Basic tier는 겹치는 export CIDR을 금지하므로 관리자 /32의 sibling 구간만 허용합니다.
  filestore_client_cidrs = flatten([for c in local.filestore_client_networks : c.contains_admin ? [
    for prefix in range(c.prefix + 1, 33) : cidrsubnet(c.cidr, prefix - c.prefix,
      floor((local.filestore_admin_number - c.first) / pow(2, 32 - prefix)) +
      (floor((local.filestore_admin_number - c.first) / pow(2, 32 - prefix)) % 2 == 0 ? 1 : -1)
    )
  ] : [c.cidr]])
}

resource "google_filestore_instance" "shared" {
  count                       = var.filestore_enabled ? 1 : 0
  project                     = var.project_id
  name                        = "${var.name}-files"
  location                    = var.filestore_tier == "REGIONAL" ? var.region : var.zone
  tier                        = var.filestore_tier
  deletion_protection_enabled = true
  deletion_protection_reason  = "DR 공유 파일 보존"
  file_shares {
    name        = "emr"
    capacity_gb = var.filestore_capacity_gb
    nfs_export_options {
      ip_ranges   = local.filestore_client_cidrs
      access_mode = "READ_WRITE"
      squash_mode = "ROOT_SQUASH"
    }
    nfs_export_options {
      ip_ranges   = [var.filestore_admin_cidr]
      access_mode = "READ_WRITE"
      squash_mode = "NO_ROOT_SQUASH"
    }
  }
  networks {
    network           = var.network
    modes             = ["MODE_IPV4"]
    connect_mode      = "PRIVATE_SERVICE_ACCESS"
    reserved_ip_range = var.psa_range_name
  }
  lifecycle {
    prevent_destroy = true
    precondition {
      condition     = length(local.filestore_client_cidrs) + 1 <= 64
      error_message = "관리자 /32 제외 후 Filestore export CIDR은 총 64개 이하여야 합니다."
    }
  }
}
