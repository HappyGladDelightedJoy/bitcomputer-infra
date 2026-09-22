resource "google_storage_bucket" "app" {
  project                     = var.project_id
  name                        = coalesce(var.app_bucket_name, "${var.project_id}-${var.name}-files")
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
  versioning { enabled = true }
  lifecycle { prevent_destroy = true }
}

resource "google_storage_bucket_iam_member" "app" {
  bucket = google_storage_bucket.app.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${var.service_account_emails["app"]}"
}

resource "google_secret_manager_secret" "app" {
  project   = var.project_id
  secret_id = "${var.name}-app"
  replication {
    auto {}
  }
  lifecycle { prevent_destroy = true }
}

resource "google_secret_manager_secret_iam_member" "read" {
  for_each  = toset(["eso", "bastion"])
  project   = var.project_id
  secret_id = google_secret_manager_secret.app.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${var.service_account_emails[each.key]}"
}
