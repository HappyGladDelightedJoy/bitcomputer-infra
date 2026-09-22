resource "google_compute_instance_iam_member" "oslogin" {
  for_each      = var.enabled ? var.operator_members : toset([])
  project       = var.project_id
  zone          = var.zone
  instance_name = var.bastion_name
  role          = "roles/compute.osAdminLogin"
  member        = each.key
}

resource "google_iap_tunnel_instance_iam_member" "ssh" {
  for_each = var.enabled ? var.operator_members : toset([])
  project  = var.project_id
  zone     = var.zone
  instance = var.bastion_name
  role     = "roles/iap.tunnelResourceAccessor"
  member   = each.key
  condition {
    title      = "SSH-only"
    expression = "destination.port == 22"
  }
}
