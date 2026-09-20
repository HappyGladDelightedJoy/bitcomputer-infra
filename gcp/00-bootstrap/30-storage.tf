resource "google_storage_bucket" "state" {
  project                     = var.project_id
  name                        = coalesce(var.state_bucket_name, "${var.project_id}-terraform-state")
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
  versioning { enabled = true }
  lifecycle { prevent_destroy = true }
  depends_on = [google_project_service.required]
}
resource "google_storage_bucket" "tools" {
  project                     = var.project_id
  name                        = coalesce(var.tools_bucket_name, "${var.project_id}-dr-tools")
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
  versioning { enabled = true }
  lifecycle { prevent_destroy = true }
  depends_on = [google_project_service.required]
}

