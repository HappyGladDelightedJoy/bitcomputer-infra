output "handoff" {
  value = var.enabled ? {
    project_id         = var.project_id
    project_number     = data.google_project.current[0].number
    region             = var.region
    connection         = "${var.name}-github"
    repository         = var.repository_name
    repository_url     = var.repository_url
    repository_enabled = var.repository_enabled
    # Provider 미노출 gitProxyUri는 조회한 project number로 구성하고 CLI에서 실제 값과 대조합니다.
    proxy_url                 = "https://${var.region}-git.developerconnect.dev/${data.google_project.current[0].number}/${var.name}-github/${var.repository_name}"
    service_account           = google_service_account.reader[0].email
    ksa                       = var.kubernetes_service_account
    workload_identity_enabled = var.enable_workload_identity_bindings
    installation_state        = google_developer_connect_connection.github[0].installation_state
  } : null
}
output "repository_count" { value = length(google_developer_connect_git_repository_link.gitops) }
output "workload_identity_count" { value = length(google_service_account_iam_member.workload_identity) }
output "git_role" { value = var.enabled ? google_project_iam_member.git_reader[0].role : null }
output "git_condition" { value = try(google_project_iam_member.git_reader[0].condition[0].expression, null) }
output "registry_names" { value = local.registry_names }
