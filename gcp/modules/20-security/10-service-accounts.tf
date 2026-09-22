locals {
  service_accounts = {
    bastion = "IAP 운영 Bastion"
    node    = "GKE 노드"
    eso     = "앱 Secret Manager 읽기"
    app     = "앱 파일 저장소"
  }
  bastion_roles = toset(concat([
    "roles/compute.viewer",
    "roles/serviceusage.serviceUsageConsumer", "roles/logging.logWriter",
    "roles/monitoring.metricWriter"
  ], var.bastion_iam_profile == "create" ? ["roles/container.admin"] : []))
}

# Keep the existing predefined-role resource keys intact in the default profile.
# Kubernetes authorization is separate; install explicit RBAC before switching.
resource "google_project_iam_custom_role" "bastion_operations" {
  count       = var.bastion_iam_profile == "operations" ? 1 : 0
  project     = var.project_id
  role_id     = "${replace(var.name, "-", "_")}_gke_operations"
  title       = "GKE existing cluster operations"
  description = "Read, connect and resize existing clusters; no cluster create/delete."
  permissions = [
    "container.clusters.get", "container.clusters.list",
    "container.clusters.getCredentials", "container.clusters.connect",
    "container.clusters.update", "container.operations.get", "container.operations.list",
  ]
}

resource "google_project_iam_member" "bastion_operations" {
  count   = var.bastion_iam_profile == "operations" ? 1 : 0
  project = var.project_id
  role    = google_project_iam_custom_role.bastion_operations[0].name
  member  = "serviceAccount:${google_service_account.workload["bastion"].email}"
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
