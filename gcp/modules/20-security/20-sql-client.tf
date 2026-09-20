resource "google_project_iam_member" "sql_client" {
  count   = var.sql_enabled ? 1 : 0
  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = "serviceAccount:${google_service_account.workload["app"].email}"
}

resource "google_project_iam_member" "sql_readiness" {
  count   = var.sql_enabled ? 1 : 0
  project = var.project_id
  role    = "roles/cloudsql.viewer"
  member  = "serviceAccount:${google_service_account.workload["bastion"].email}"
}

output "sql_proxy_role" {
  value = var.sql_enabled ? google_project_iam_member.sql_client[0].role : null
}
