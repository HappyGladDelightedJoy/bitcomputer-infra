output "bastion" {
  value = var.bastion_enabled ? {
    name       = google_compute_instance.bastion[0].name
    zone       = google_compute_instance.bastion[0].zone
    private_ip = google_compute_instance.bastion[0].network_interface[0].network_ip
  } : null
}
output "bastion_private_ip" { value = var.bastion_enabled ? google_compute_address.bastion[0].address : null }
output "bastion_public_ip_count" { value = var.bastion_enabled ? length(google_compute_instance.bastion[0].network_interface[0].access_config) : 0 }
output "bastion_oslogin_enabled" { value = var.bastion_enabled ? google_compute_instance.bastion[0].metadata["enable-oslogin"] == "TRUE" : false }

output "waf_rules" {
  value = !var.edge_enabled || var.service_domain == null ? [] : [
    for rule in google_compute_security_policy.edge[0].rule : {
      priority   = rule.priority
      action     = rule.action
      preview    = rule.preview
      expression = try(rule.match[0].expr[0].expression, null)
    } if rule.priority < 1000
  ]
}
output "edge" {
  value = !var.edge_enabled || var.service_domain == null ? null : {
    domain            = var.service_domain
    address_name      = google_compute_global_address.https[0].name
    address           = google_compute_global_address.https[0].address
    certificate_map   = google_certificate_manager_certificate_map.https[0].name
    security_policy   = google_compute_security_policy.edge[0].name
    dns_authorization = google_certificate_manager_dns_authorization.https[0].dns_resource_record
  }
}

output "certificate" {
  value = (var.edge_enabled || var.certificate_enabled) && var.service_domain != null ? {
    name              = google_certificate_manager_certificate.https[0].name
    domain            = var.service_domain
    dns_authorization = google_certificate_manager_dns_authorization.https[0].dns_resource_record
  } : null
}
