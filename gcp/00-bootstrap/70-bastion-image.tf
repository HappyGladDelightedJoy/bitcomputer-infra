locals {
  bastion_image_build_zone    = coalesce(var.bastion_image_build_zone, "${var.region}-a")
  bastion_image_builder_email = "${var.project_name}-image-builder@${var.project_id}.iam.gserviceaccount.com"
  bastion_image_vm_email      = "${var.project_name}-image-vm@${var.project_id}.iam.gserviceaccount.com"
  bastion_image_builder_roles = toset([
    "roles/compute.instanceAdmin.v1",
    "roles/compute.osAdminLogin",
    "roles/compute.storageAdmin",
    "roles/iap.tunnelResourceAccessor",
  ])
}

# 운영 DR VPC와 분리된 이미지 제작망이다. 기본 라우트·NAT·peering을 두지 않는다.
resource "google_compute_network" "bastion_image" {
  name                            = "${var.project_name}-bastion-image"
  project                         = var.project_id
  auto_create_subnetworks         = false
  delete_default_routes_on_create = true
  routing_mode                    = "REGIONAL"

  depends_on = [google_project_service.required]
}

resource "google_compute_subnetwork" "bastion_image" {
  name                     = "${var.project_name}-bastion-image"
  project                  = var.project_id
  region                   = var.region
  network                  = google_compute_network.bastion_image.id
  ip_cidr_range            = var.bastion_image_build_subnet_cidr
  private_ip_google_access = false
  description              = "Isolated Packer subnet for the immutable DR Bastion image"
}

resource "google_service_account" "bastion_image_builder" {
  project      = var.project_id
  account_id   = "${var.project_name}-image-builder"
  display_name = "Bastion image Packer runner"
  description  = "Impersonated by approved operators; creates temporary build resources and images"
}

resource "google_service_account" "bastion_image_vm" {
  project      = var.project_id
  account_id   = "${var.project_name}-image-vm"
  display_name = "Bastion image temporary VM"
  description  = "Attached only to the temporary Packer build VM and granted no project role"
}

resource "google_project_iam_member" "bastion_image_builder" {
  for_each = local.bastion_image_builder_roles

  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${local.bastion_image_builder_email}"

  dynamic "condition" {
    for_each = each.value == "roles/iap.tunnelResourceAccessor" ? [true] : []
    content {
      title       = "bastion-image-ssh-only"
      description = "Packer may open only an SSH tunnel through IAP"
      expression  = "destination.port == 22"
    }
  }
}

resource "google_service_account_iam_member" "bastion_image_vm_act_as" {
  service_account_id = google_service_account.bastion_image_vm.name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${local.bastion_image_builder_email}"
}

resource "google_service_account_iam_member" "bastion_image_operator" {
  for_each = var.bastion_image_build_operators

  service_account_id = google_service_account.bastion_image_builder.name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = each.value
}

# Packer는 공인 IP 없이 IAP TCP forwarding으로만 SSH한다.
resource "google_compute_firewall" "bastion_image_iap" {
  name      = "${var.project_name}-bastion-image-iap-ssh"
  project   = var.project_id
  network   = google_compute_network.bastion_image.id
  direction = "INGRESS"
  priority  = 1000

  source_ranges           = ["35.235.240.0/20"]
  target_service_accounts = [local.bastion_image_vm_email]

  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
}

# 오프라인 bundle을 IAP로 올리므로 임시 VM에 일반 egress가 필요하지 않다.
resource "google_compute_firewall" "bastion_image_deny_egress" {
  name      = "${var.project_name}-bastion-image-deny-egress"
  project   = var.project_id
  network   = google_compute_network.bastion_image.id
  direction = "EGRESS"
  priority  = 65534

  destination_ranges      = ["0.0.0.0/0"]
  target_service_accounts = [local.bastion_image_vm_email]

  deny {
    protocol = "all"
  }
}
