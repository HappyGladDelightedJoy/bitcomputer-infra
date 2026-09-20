resource "google_artifact_registry_repository" "docker" {
  for_each      = var.repository_names
  project       = var.project_id
  location      = var.region
  repository_id = each.value
  description   = "DR ${each.key} 전용 사설 저장소"
  format        = "DOCKER"
  docker_config { immutable_tags = true }
  lifecycle { prevent_destroy = true }
  depends_on = [google_project_service.required]
}

