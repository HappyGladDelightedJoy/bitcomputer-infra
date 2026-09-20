mock_provider "google" {}
variables {
  project_id       = "unit-test-project"
  name             = "test-dr"
  region           = "asia-northeast3"
  network          = "projects/unit-test-project/global/networks/test-dr-vpc"
  enabled          = true
  advertised_cidrs = ["10.80.0.0/20", "10.90.0.0/16"]
  aws_cidrs        = ["10.20.0.0/16"]
  peer_interfaces  = { "0" = "198.51.100.10", "1" = "198.51.100.11" }
  tunnels = {
    aws-a = { gateway_interface = 0, peer_interface = 0, local_bgp_ip = "169.254.10.1", peer_bgp_ip = "169.254.10.2", bgp_cidr = "169.254.10.0/30", peer_asn = 64512 }
    aws-b = { gateway_interface = 1, peer_interface = 1, local_bgp_ip = "169.254.11.1", peer_bgp_ip = "169.254.11.2", bgp_cidr = "169.254.11.0/30", peer_asn = 64512 }
  }
  shared_secrets = { aws-a = "TEST-ONLY-SHARED-SECRET-A", aws-b = "TEST-ONLY-SHARED-SECRET-B" }
}
run "two_endpoint_ha" {
  command = plan
  module { source = "../../modules/25-vpn" }
  assert {
    condition     = length(google_compute_vpn_tunnel.aws) == 2 && google_compute_external_vpn_gateway.aws[0].redundancy_type == "TWO_IPS_REDUNDANCY"
    error_message = "2 endpoint topology가 GCP 양쪽 interface를 사용해야 합니다."
  }
  assert {
    condition     = google_compute_vpn_tunnel.aws["aws-b"].vpn_gateway_interface == 1 && google_compute_vpn_tunnel.aws["aws-b"].peer_external_gateway_interface == 1
    error_message = "입력한 GCP/AWS interface 대응을 유지해야 합니다."
  }
  assert {
    condition     = google_compute_router_route_policy.aws_import[0].terms[1].actions[0].expression == "drop()" && alltrue([for p in google_compute_router_peer.aws : length(p.import_policies) == 1])
    error_message = "모든 BGP peer는 AWS 허용 목록 외 경로를 차단해야 합니다."
  }
  assert {
    condition     = contains([for r in google_compute_router.main[0].bgp[0].advertised_ip_ranges : r.range], "10.90.0.0/16") && !issensitive(output.gateway)
    error_message = "PSA는 광고하되 VPN secret은 output에 포함하지 않아야 합니다."
  }
}
run "four_endpoint_ha" {
  command = plan
  module { source = "../../modules/25-vpn" }
  variables {
    peer_interfaces = { "0" = "198.51.100.10", "1" = "198.51.100.11", "2" = "198.51.100.12", "3" = "198.51.100.13" }
    tunnels = {
      aws-a = { gateway_interface = 0, peer_interface = 0, local_bgp_ip = "169.254.10.1", peer_bgp_ip = "169.254.10.2", bgp_cidr = "169.254.10.0/30", peer_asn = 64512 }
      aws-b = { gateway_interface = 0, peer_interface = 1, local_bgp_ip = "169.254.11.1", peer_bgp_ip = "169.254.11.2", bgp_cidr = "169.254.11.0/30", peer_asn = 64512 }
      aws-c = { gateway_interface = 1, peer_interface = 2, local_bgp_ip = "169.254.12.1", peer_bgp_ip = "169.254.12.2", bgp_cidr = "169.254.12.0/30", peer_asn = 64512 }
      aws-d = { gateway_interface = 1, peer_interface = 3, local_bgp_ip = "169.254.13.1", peer_bgp_ip = "169.254.13.2", bgp_cidr = "169.254.13.0/30", peer_asn = 64512 }
    }
    shared_secrets = { aws-a = "TEST-ONLY-SECRET-A", aws-b = "TEST-ONLY-SECRET-B", aws-c = "TEST-ONLY-SECRET-C", aws-d = "TEST-ONLY-SECRET-D" }
  }
  assert {
    condition     = length(google_compute_vpn_tunnel.aws) == 4 && google_compute_external_vpn_gateway.aws[0].redundancy_type == "FOUR_IPS_REDUNDANCY" && google_compute_vpn_tunnel.aws["aws-c"].vpn_gateway_interface == 1 && google_compute_vpn_tunnel.aws["aws-c"].peer_external_gateway_interface == 2
    error_message = "4 endpoint topology는 명시된 4개 AWS endpoint와 GCP interface 대응을 보존해야 합니다."
  }
}
run "disabled_tunnels_rejected" {
  command = plan
  module { source = "../../modules/25-vpn" }
  variables { enabled = false }
  expect_failures = [var.tunnels]
}
run "empty_secret_rejected" {
  command = plan
  module { source = "../../modules/25-vpn" }
  variables { shared_secrets = { aws-a = "", aws-b = "TEST-ONLY-SHARED-SECRET-B" } }
  expect_failures = [var.shared_secrets]
}
run "default_import_rejected" {
  command = plan
  module { source = "../../modules/25-vpn" }
  variables { aws_cidrs = ["0.0.0.0/0"] }
  expect_failures = [var.aws_cidrs]
}

