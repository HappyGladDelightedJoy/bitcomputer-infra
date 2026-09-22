data "google_project" "current" {
  count      = var.enabled ? 1 : 0
  project_id = var.project_id
}

resource "google_developer_connect_connection" "github" {
  count           = var.enabled ? 1 : 0
  project         = var.project_id
  location        = var.region
  connection_id   = "${var.name}-github"
  deletion_policy = "PREVENT"
  github_config { github_app = "DEVELOPER_CONNECT" }
  lifecycle {
    prevent_destroy = true
    # GitHub 승인 과정에서 Google이 저장한 인증 정보를 보존합니다.
    ignore_changes = [github_config[0].authorizer_credential, github_config[0].app_installation_id]
  }
}

resource "google_developer_connect_git_repository_link" "gitops" {
  count                  = var.enabled && var.repository_enabled ? 1 : 0
  project                = var.project_id
  location               = var.region
  parent_connection      = google_developer_connect_connection.github[0].connection_id
  git_repository_link_id = var.repository_name
  clone_uri              = var.repository_url
  deletion_policy        = "PREVENT"
  lifecycle { prevent_destroy = true }
}
