resource "google_dns_managed_zone" "private_apis" {
  for_each   = toset(["googleapis.com", "pkg.dev", "gcr.io", "developerconnect.dev"])
  project    = var.project_id
  name       = "${var.name}-${replace(each.key, ".", "-")}"
  dns_name   = "${each.key}."
  visibility = "private"
  private_visibility_config {
    networks { network_url = google_compute_network.main.id }
  }
}
resource "google_dns_record_set" "private_vip" {
  project      = var.project_id
  managed_zone = google_dns_managed_zone.private_apis["googleapis.com"].name
  name         = "private.googleapis.com."
  type         = "A"
  ttl          = 300
  rrdatas      = ["199.36.153.8", "199.36.153.9", "199.36.153.10", "199.36.153.11"]
}
resource "google_dns_record_set" "wildcard" {
  for_each     = google_dns_managed_zone.private_apis
  project      = var.project_id
  managed_zone = each.value.name
  name         = "*.${each.key}."
  type         = "CNAME"
  ttl          = 300
  rrdatas      = ["private.googleapis.com."]
}
resource "google_dns_record_set" "apex" {
  for_each     = google_dns_managed_zone.private_apis
  project      = var.project_id
  managed_zone = each.value.name
  name         = "${each.key}."
  type         = "A"
  ttl          = 300
  rrdatas      = ["199.36.153.8", "199.36.153.9", "199.36.153.10", "199.36.153.11"]
}
