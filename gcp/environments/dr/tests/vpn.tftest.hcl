mock_provider "google" {}
variables {
  project_id       = "unit-test-project"
  name             = "test-dr"
  region           = "asia-northeast3"
  network          = "projects/unit-test-project/global/networks/test-dr-vpc"
  advertised_cidrs = ["10.80.0.0/20", "10.84.0.0/14", "10.88.0.0/20", "10.90.0.0/16"]
  aws_cidrs        = ["10.20.0.0/16"]
}
run "gateway_only_stage" {
  command = plan
  module { source = "../../modules/20-vpn" }
  variables { enabled = true }
  assert {
    condition     = length(google_compute_ha_vpn_gateway.main) == 1 && length(google_compute_vpn_tunnel.aws) == 0
    error_message = "첫 단계는 GCP gateway만 생성할 수 있어야 합니다."
  }
}
run "default_advertisement_rejected" {
  command = plan
  module { source = "../../modules/20-vpn" }
  variables { advertised_cidrs = ["0.0.0.0/0"] }
  expect_failures = [var.advertised_cidrs]
}
run "missing_peer_rejected" {
  command = plan
  module { source = "../../modules/20-vpn" }
  variables {
    enabled        = true
    tunnels        = { first = { gateway_interface = 0, peer_interface = 0, local_bgp_ip = "169.254.10.1", peer_bgp_ip = "169.254.10.2", bgp_cidr = "169.254.10.0/30", peer_asn = 64512 } }
    shared_secrets = { first = "TEST-ONLY-SHARED-SECRET" }
  }
  expect_failures = [var.tunnels]
}

