resource "google_compute_global_address" "https" {
  count   = var.edge_enabled && var.service_domain != null ? 1 : 0
  project = var.project_id
  name    = "${var.name}-https"
}

resource "google_certificate_manager_dns_authorization" "https" {
  count   = (var.edge_enabled || var.certificate_enabled) && var.service_domain != null ? 1 : 0
  project = var.project_id
  name    = "${var.name}-https"
  domain  = var.service_domain
}

resource "google_certificate_manager_certificate" "https" {
  count   = (var.edge_enabled || var.certificate_enabled) && var.service_domain != null ? 1 : 0
  project = var.project_id
  name    = "${var.name}-https"
  managed {
    domains            = [var.service_domain]
    dns_authorizations = [google_certificate_manager_dns_authorization.https[0].id]
  }
}

resource "google_certificate_manager_certificate_map" "https" {
  count   = (var.edge_enabled || var.certificate_enabled) && var.service_domain != null ? 1 : 0
  project = var.project_id
  name    = "${var.name}-https"
}

resource "google_certificate_manager_certificate_map_entry" "https" {
  count        = (var.edge_enabled || var.certificate_enabled) && var.service_domain != null ? 1 : 0
  project      = var.project_id
  name         = "${var.name}-https"
  map          = google_certificate_manager_certificate_map.https[0].name
  hostname     = var.service_domain
  certificates = [google_certificate_manager_certificate.https[0].id]
}

resource "google_compute_security_policy" "edge" {
  count   = var.edge_enabled && var.service_domain != null ? 1 : 0
  project = var.project_id
  name    = "${var.name}-edge"
  dynamic "rule" {
    for_each = { "100" = "sqli-v33-stable", "200" = "xss-v33-stable" }
    content {
      priority    = tonumber(rule.key)
      action      = "deny(403)"
      preview     = var.waf_preview
      description = "OWASP CRS 3.3 ${rule.value}"
      match {
        expr {
          expression = "evaluatePreconfiguredWaf('${rule.value}', {'sensitivity': ${var.waf_sensitivity}})"
        }
      }
    }
  }
  rule {
    priority    = 1000
    action      = "throttle"
    description = "IP당 분당 1000개 요청 초과 시 429"
    match {
      versioned_expr = "SRC_IPS_V1"
      config { src_ip_ranges = ["*"] }
    }
    rate_limit_options {
      conform_action = "allow"
      exceed_action  = "deny(429)"
      enforce_on_key = "IP"
      rate_limit_threshold {
        count        = 1000
        interval_sec = 60
      }
    }
  }
  rule {
    priority = 2147483647
    action   = "allow"
    match {
      versioned_expr = "SRC_IPS_V1"
      config { src_ip_ranges = ["*"] }
    }
  }
}
