output "bastion" {
  value = {
    name       = google_compute_instance.bastion.name
    zone       = google_compute_instance.bastion.zone
    private_ip = google_compute_instance.bastion.network_interface[0].network_ip
  }
}
output "bastion_private_ip" { value = google_compute_address.bastion.address }
output "bastion_public_ip_count" { value = length(google_compute_instance.bastion.network_interface[0].access_config) }
output "bastion_oslogin_enabled" { value = google_compute_instance.bastion.metadata["enable-oslogin"] == "TRUE" }

output "waf_rules" {
  value = var.service_domain == null ? [] : [
    for rule in google_compute_security_policy.edge[0].rule : {
      priority   = rule.priority
      action     = rule.action
      preview    = rule.preview
      expression = try(rule.match[0].expr[0].expression, null)
    } if rule.priority < 1000
  ]
}
output "edge" {
  value = var.service_domain == null ? null : {
    domain            = var.service_domain
    address_name      = google_compute_global_address.https[0].name
    address           = google_compute_global_address.https[0].address
    certificate_map   = google_certificate_manager_certificate_map.https[0].name
    security_policy   = google_compute_security_policy.edge[0].name
    dns_authorization = google_certificate_manager_dns_authorization.https[0].dns_resource_record
  }
}
