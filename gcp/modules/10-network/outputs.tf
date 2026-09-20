output "network" { value = google_compute_network.main.id }
output "subnetwork" { value = google_compute_subnetwork.app.id }
output "psa_range_name" { value = google_compute_global_address.psa.name }
output "pod_range_name" { value = "pods" }
output "service_range_name" { value = "services" }
output "node_network_tag" { value = local.node_tag }
output "bastion_network_tag" { value = local.bastion_tag }
output "advertised_cidrs" { value = [var.app_cidr, var.pod_cidr, var.service_cidr, var.psa_cidr] }

