locals {
  registry_names = toset([var.repository_names.charts])
}

resource "google_service_account" "reader" {
  count        = var.enabled ? 1 : 0
  project      = var.project_id
  account_id   = "${var.name}-gitops"
  display_name = "Argo CD Git proxy·OCI 읽기"
}

resource "google_project_iam_member" "git_reader" {
  count   = var.enabled ? 1 : 0
  project = var.project_id
  role    = "roles/developerconnect.gitProxyReader"
  member  = "serviceAccount:${google_service_account.reader[0].email}"
  # Developer Connect는 resource.name IAM 조건을 지원하지 않습니다.
}

resource "google_artifact_registry_repository_iam_member" "reader" {
  for_each   = var.enabled ? local.registry_names : toset([])
  project    = var.project_id
  location   = var.region
  repository = each.key
  role       = "roles/artifactregistry.reader"
  member     = "serviceAccount:${google_service_account.reader[0].email}"
}

resource "google_service_account_iam_member" "workload_identity" {
  count              = var.enabled && var.enable_workload_identity_bindings ? 1 : 0
  service_account_id = google_service_account.reader[0].name
  role               = "roles/iam.workloadIdentityUser"
  member             = "serviceAccount:${var.project_id}.svc.id.goog[${var.kubernetes_service_account}]"
}
