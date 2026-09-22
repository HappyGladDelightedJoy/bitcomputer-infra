locals {
  ci_repositories = var.github_ci_enabled ? var.github_repositories : {}
  ci_registry_access = var.github_ci_enabled && length(var.github_repositories) == 2 ? {
    emr-images    = { account = "emr", repository = var.repository_names.images }
    gitops-charts = { account = "gitops", repository = var.repository_names.charts }
    gitops-mirror = { account = "gitops", repository = var.repository_names.mirror }
  } : {}
}

resource "google_iam_workload_identity_pool" "github" {
  count                     = var.github_ci_enabled ? 1 : 0
  project                   = var.project_id
  workload_identity_pool_id = "emr-github-actions"
  display_name              = "EMR GCP artifact publication"
  depends_on                = [google_project_service.required]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  for_each                           = local.ci_repositories
  project                            = var.project_id
  workload_identity_pool_id          = google_iam_workload_identity_pool.github[0].workload_identity_pool_id
  workload_identity_pool_provider_id = "github-${each.key}"
  attribute_mapping = {
    "google.subject"                = "assertion.sub"
    "attribute.repository_id"       = "assertion.repository_id"
    "attribute.repository_owner_id" = "assertion.repository_owner_id"
  }
  attribute_condition = join(" && ", [
    "assertion.repository_owner_id == '${var.github_owner_id}'",
    "assertion.repository_id == '${each.value.id}'",
    "assertion.ref == 'refs/heads/main'",
    "assertion.environment == 'gcp-dr'",
    "assertion.workflow_ref == '${each.value.name}/.github/workflows/gcp-artifacts.yml@refs/heads/main'"
  ])
  oidc { issuer_uri = "https://token.actions.githubusercontent.com" }
}

resource "google_service_account" "github" {
  for_each     = local.ci_repositories
  project      = var.project_id
  account_id   = "emr-github-${each.key}"
  display_name = "${each.key} GCP artifact publisher"
}

resource "google_service_account_iam_member" "github" {
  for_each           = local.ci_repositories
  service_account_id = google_service_account.github[each.key].name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github[0].name}/attribute.repository_id/${each.value.id}"
}

resource "google_artifact_registry_repository_iam_member" "github" {
  for_each   = local.ci_registry_access
  project    = var.project_id
  location   = var.region
  repository = each.value.repository
  role       = "roles/artifactregistry.writer"
  member     = "serviceAccount:${google_service_account.github[each.value.account].email}"
  depends_on = [google_artifact_registry_repository.docker]
}
