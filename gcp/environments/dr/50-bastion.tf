resource "google_compute_address" "bastion" {
  project      = var.project_id
  name         = "${var.name}-bastion"
  region       = var.region
  address_type = "INTERNAL"
  subnetwork   = module.network.subnetwork
  address      = cidrhost(var.app_cidr, 2)
}

resource "google_compute_instance" "bastion" {
  project                   = var.project_id
  name                      = "${var.name}-bastion"
  zone                      = var.zone
  machine_type              = var.bastion_machine_type
  allow_stopping_for_update = true
  tags                      = [module.network.bastion_network_tag]
  boot_disk {
    initialize_params {
      image = var.bastion_image
      size  = 20
      type  = "pd-balanced"
    }
  }
  network_interface {
    subnetwork = module.network.subnetwork
    network_ip = google_compute_address.bastion.address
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
    email  = google_service_account.workload["bastion"].email
    scopes = ["cloud-platform"]
  }
}
