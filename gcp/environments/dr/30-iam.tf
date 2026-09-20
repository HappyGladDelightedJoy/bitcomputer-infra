locals {
  service_accounts = {
    bastion = "IAP 운영 Bastion"
    node    = "GKE 노드"
    eso     = "앱 Secret Manager 읽기"
    app     = "앱 파일 저장소"
  }
  bastion_roles = toset([
    "roles/container.admin", "roles/compute.viewer",
    "roles/serviceusage.serviceUsageConsumer", "roles/logging.logWriter",
    "roles/monitoring.metricWriter"
  ])
}
resource "google_service_account" "workload" {
  for_each     = local.service_accounts
  project      = var.project_id
  account_id   = "${var.name}-${each.key}"
  display_name = each.value
}
resource "google_project_iam_member" "bastion" {
  for_each = local.bastion_roles
  project  = var.project_id
  role     = each.key
  member   = "serviceAccount:${google_service_account.workload["bastion"].email}"
}
resource "google_project_iam_member" "node" {
  project = var.project_id
  role    = "roles/container.defaultNodeServiceAccount"
  member  = "serviceAccount:${google_service_account.workload["node"].email}"
}
resource "google_service_account_iam_member" "bastion_node_act_as" {
  service_account_id = google_service_account.workload["node"].name
  role               = "roles/iam.serviceAccountUser"
  member             = "serviceAccount:${google_service_account.workload["bastion"].email}"
}
resource "google_service_account_iam_member" "operator_act_as" {
  for_each           = var.operator_members
  service_account_id = google_service_account.workload["bastion"].name
  role               = "roles/iam.serviceAccountUser"
  member             = each.key
}
resource "google_project_iam_member" "operator_viewer" {
  for_each = var.operator_members
  project  = var.project_id
  role     = "roles/compute.viewer"
  member   = each.key
}
resource "google_compute_instance_iam_member" "oslogin" {
  for_each      = var.operator_members
  project       = var.project_id
  zone          = var.zone
  instance_name = google_compute_instance.bastion.name
  role          = "roles/compute.osAdminLogin"
  member        = each.key
}
resource "google_iap_tunnel_instance_iam_member" "ssh" {
  for_each = var.operator_members
  project  = var.project_id
  zone     = var.zone
  instance = google_compute_instance.bastion.name
  role     = "roles/iap.tunnelResourceAccessor"
  member   = each.key
  condition {
    title      = "SSH-only"
    expression = "destination.port == 22"
  }
}
resource "google_storage_bucket_iam_member" "tools" {
  bucket = coalesce(var.tools_bucket_name, "${var.project_id}-dr-tools")
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_service_account.workload["bastion"].email}"
}
resource "google_artifact_registry_repository_iam_member" "read" {
  for_each   = { for pair in setproduct(keys(var.repository_names), ["node", "bastion"]) : "${pair[0]}-${pair[1]}" => { repo = pair[0], account = pair[1] } }
  project    = var.project_id
  location   = var.region
  repository = var.repository_names[each.value.repo]
  role       = "roles/artifactregistry.reader"
  member     = "serviceAccount:${google_service_account.workload[each.value.account].email}"
}
resource "google_service_account_iam_member" "workload_identity" {
  for_each = var.enable_workload_identity_bindings ? {
    eso = var.eso_kubernetes_service_account
    app = var.app_kubernetes_service_account
  } : {}
  service_account_id = google_service_account.workload[each.key].name
  role               = "roles/iam.workloadIdentityUser"
  member             = "serviceAccount:${var.project_id}.svc.id.goog[${each.value}]"
}

