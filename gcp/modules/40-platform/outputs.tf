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
