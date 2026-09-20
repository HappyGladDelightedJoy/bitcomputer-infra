output "state_bucket" { value = google_storage_bucket.state.name }
output "tools_bucket" { value = google_storage_bucket.tools.name }
output "artifact_registry" {
  value = { for purpose, repo in google_artifact_registry_repository.docker : purpose => "${repo.location}-docker.pkg.dev/${var.project_id}/${repo.repository_id}" }
}
