module "data" {
  source                         = "../../modules/30-data"
  project_id                     = var.project_id
  name                           = var.name
  region                         = var.region
  zone                           = var.zone
  network                        = module.network.network
  psa_range_name                 = module.network.psa_range_name
  client_cidrs                   = [var.app_cidr, var.pod_cidr]
  filestore_admin_cidr           = "${google_compute_address.bastion.address}/32"
  sql_enabled                    = var.sql_enabled
  sql_role                       = var.sql_role
  sql_tier                       = var.sql_tier
  database_name                  = var.database_name
  external_source                = var.external_source
  replication_password           = var.replication_password
  replication_client_certificate = var.replication_client_certificate
  replication_client_key         = var.replication_client_key
  redis_enabled                  = var.redis_enabled
  redis_memory_gb                = var.redis_memory_gb
  redis_tls_enabled              = var.redis_tls_enabled
  filestore_enabled              = var.filestore_enabled
  filestore_tier                 = var.filestore_tier
  filestore_capacity_gb          = var.filestore_capacity_gb
  depends_on                     = [module.network]
}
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
  member = "serviceAccount:${google_service_account.workload["app"].email}"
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
  member    = "serviceAccount:${google_service_account.workload[each.key].email}"
}
