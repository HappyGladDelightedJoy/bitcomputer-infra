mock_provider "google" {}
run "private_routes" {
  command = plan
  module { source = "../../modules/10-network" }
  variables {
    project_id = "unit-test-project"
    name       = "test-dr"
    region     = "asia-northeast3"
  }
  assert {
    condition     = google_compute_network.main.auto_create_subnetworks == false && google_compute_network.main.delete_default_routes_on_create
    error_message = "자동 subnet 및 인터넷 기본 경로를 제거해야 합니다."
  }
  assert {
    condition     = google_compute_subnetwork.app.private_ip_google_access && google_compute_route.google_apis.dest_range == "199.36.153.8/30"
    error_message = "인터넷 없이 Google private API VIP에 접근해야 합니다."
  }
  assert {
    condition     = google_compute_firewall.deny_egress.direction == "EGRESS" && contains(google_compute_firewall.deny_egress.destination_ranges, "0.0.0.0/0")
    error_message = "일반 인터넷 egress를 차단해야 합니다."
  }
  assert {
    condition     = google_compute_network_peering_routes_config.psa.export_custom_routes
    error_message = "Cloud SQL에서 AWS로 돌아가는 VPN 경로를 PSA로 export해야 합니다."
  }
}
run "overlap_rejected" {
  command = plan
  module { source = "../../modules/10-network" }
  variables {
    project_id = "unit-test-project"
    name       = "test-dr"
    region     = "asia-northeast3"
    aws_cidrs  = ["10.80.0.0/16"]
  }
  expect_failures = [google_compute_network.main]
}

