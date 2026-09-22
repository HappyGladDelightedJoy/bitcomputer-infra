locals {
  services = toset([
    "compute.googleapis.com", "container.googleapis.com", "iam.googleapis.com",
    "iamcredentials.googleapis.com", "iap.googleapis.com", "oslogin.googleapis.com",
    "dns.googleapis.com", "servicenetworking.googleapis.com", "sqladmin.googleapis.com",
    "datamigration.googleapis.com",
    "redis.googleapis.com", "file.googleapis.com", "storage.googleapis.com",
    "artifactregistry.googleapis.com", "secretmanager.googleapis.com",
    "logging.googleapis.com", "monitoring.googleapis.com", "serviceusage.googleapis.com",
    "certificatemanager.googleapis.com", "developerconnect.googleapis.com",
    "sts.googleapis.com"
  ])
}
resource "google_project_service" "required" {
  for_each           = local.services
  project            = var.project_id
  service            = each.key
  disable_on_destroy = false
}
