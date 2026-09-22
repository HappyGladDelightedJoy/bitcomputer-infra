output "cache" {
  value = var.enabled ? {
    host = google_redis_instance.cache[0].host
    port = google_redis_instance.cache[0].port
  } : null
}
