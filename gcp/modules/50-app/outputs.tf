output "bucket_name" { value = google_storage_bucket.app.name }
output "secret_id" { value = google_secret_manager_secret.app.secret_id }
output "bucket_protection" {
  value = {
    versioning               = google_storage_bucket.app.versioning[0].enabled
    public_access_prevention = google_storage_bucket.app.public_access_prevention
    force_destroy            = google_storage_bucket.app.force_destroy
  }
}
output "secret_reader_count" { value = length(google_secret_manager_secret_iam_member.read) }
