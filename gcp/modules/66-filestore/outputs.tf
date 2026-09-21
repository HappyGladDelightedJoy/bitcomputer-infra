output "share" {
  value = var.enabled ? {
    location   = google_filestore_instance.shared[0].location
    ip_address = google_filestore_instance.shared[0].networks[0].ip_addresses[0]
    file_share = google_filestore_instance.shared[0].file_shares[0].name
  } : null
}
