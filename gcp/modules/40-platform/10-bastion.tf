resource "google_compute_address" "bastion" {
  count        = var.bastion_enabled ? 1 : 0
  project      = var.project_id
  name         = "${var.name}-bastion"
  region       = var.region
  address_type = "INTERNAL"
  subnetwork   = var.subnetwork
  address      = cidrhost(var.app_cidr, 2)
}

resource "google_compute_instance" "bastion" {
  count                     = var.bastion_enabled ? 1 : 0
  project                   = var.project_id
  name                      = "${var.name}-bastion"
  zone                      = var.zone
  machine_type              = var.bastion_machine_type
  allow_stopping_for_update = true
  tags                      = [var.bastion_network_tag]
  boot_disk {
    initialize_params {
      image = var.bastion_image
      size  = 20
      type  = "pd-balanced"
    }
  }
  network_interface {
    subnetwork = var.subnetwork
    network_ip = google_compute_address.bastion[0].address
  }
  metadata = {
    enable-oslogin         = "TRUE"
    block-project-ssh-keys = "TRUE"
    serial-port-enable     = "FALSE"
  }
  shielded_instance_config {
    enable_secure_boot          = true
    enable_vtpm                 = true
    enable_integrity_monitoring = true
  }
  service_account {
    email  = var.bastion_service_account
    scopes = ["cloud-platform"]
  }
}
