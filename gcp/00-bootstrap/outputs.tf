output "state_bucket" { value = google_storage_bucket.state.name }
output "tools_bucket" { value = google_storage_bucket.tools.name }
output "artifact_registry" {
  value = { for purpose, repo in google_artifact_registry_repository.docker : purpose => "${repo.location}-docker.pkg.dev/${var.project_id}/${repo.repository_id}" }
}
output "github_publish" {
  value = { for key, repository in local.ci_repositories : key => {
    workload_identity_provider = google_iam_workload_identity_pool_provider.github[key].name
    service_account            = google_service_account.github[key].email
    project_id                 = var.project_id
    region                     = var.region
    repository                 = repository.name
    environment                = "gcp-dr"
  } }
}
