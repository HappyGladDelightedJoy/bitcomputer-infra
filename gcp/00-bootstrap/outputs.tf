output "state_bucket" { value = google_storage_bucket.state.name }
output "tools_bucket" { value = google_storage_bucket.tools.name }
output "bastion_image_build" {
  description = "Packer var-file에 넣는 전용 빌드 경계. 시크릿은 포함하지 않습니다."
  value = {
    project_id              = var.project_id
    region                  = var.region
    zone                    = local.bastion_image_build_zone
    network                 = google_compute_network.bastion_image.id
    subnetwork              = google_compute_subnetwork.bastion_image.id
    builder_service_account = local.bastion_image_builder_email
    vm_service_account      = local.bastion_image_vm_email
  }
}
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
