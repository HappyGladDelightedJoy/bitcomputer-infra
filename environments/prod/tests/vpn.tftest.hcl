mock_provider "aws" {}

variables {
  name_prefix     = "emr-test"
  common_tags     = { Environment = "test" }
  vpc_id          = "vpc-0123456789abcdef0"
  route_table_ids = { data = "rtb-0123456789abcdef0" }
  remote_cidrs    = ["10.90.0.0/16"]
  peer_interfaces = { "0" = "34.1.1.1", "1" = "34.1.1.2" }
  shared_secrets = {
    "gcp-0-tunnel-1" = "TestSecret000000000000000000000001"
    "gcp-0-tunnel-2" = "TestSecret000000000000000000000002"
    "gcp-1-tunnel-1" = "TestSecret000000000000000000000003"
    "gcp-1-tunnel-2" = "TestSecret000000000000000000000004"
  }
}

run "disabled_creates_no_gateway_routes_or_connections" {
  command = plan
  module { source = "../../modules/25-vpn" }
  assert {
    condition     = length(aws_vpn_gateway.main) == 0 && length(aws_customer_gateway.gcp) == 0 && length(aws_vpn_connection.gcp) == 0 && length(aws_route.gcp) == 0
    error_message = "Existing deployments must not acquire a VPN unless enabled."
  }
}

run "two_ha_interfaces_get_four_ikev2_bgp_tunnels_and_scoped_return_route" {
  command = plan
  module { source = "../../modules/25-vpn" }
  variables { enabled = true }
  assert {
    condition = length(aws_customer_gateway.gcp) == 2 && length(aws_vpn_connection.gcp) == 2 && alltrue([for c in aws_vpn_connection.gcp :
      !c.static_routes_only && c.tunnel1_ike_versions == toset(["ikev2"]) && c.tunnel2_ike_versions == toset(["ikev2"])
    ])
    error_message = "Each GCP HA interface requires an AWS connection with two IKEv2 BGP tunnels."
  }
  assert {
    condition     = length(aws_route.gcp) == 1 && aws_route.gcp["data:10.90.0.0/16"].destination_cidr_block == "10.90.0.0/16" && aws_route.gcp["data:10.90.0.0/16"].route_table_id == "rtb-0123456789abcdef0"
    error_message = "Only the selected private return range/table may be routed to GCP."
  }
  assert {
    condition     = aws_vpn_connection.gcp["0"].tunnel1_inside_cidr == "169.254.21.0/30" && aws_vpn_connection.gcp["1"].tunnel2_inside_cidr == "169.254.24.0/30" && aws_customer_gateway.gcp["1"].ip_address == "34.1.1.2" && aws_customer_gateway.gcp["0"].bgp_asn != aws_vpn_gateway.main[0].amazon_side_asn
    error_message = "Tunnel addresses and distinct ASNs must match the cross-cloud handoff."
  }
}

run "default_route_is_rejected" {
  command = plan
  module { source = "../../modules/25-vpn" }
  variables { remote_cidrs = ["0.0.0.0/0"] }
  expect_failures = [var.remote_cidrs]
}

run "missing_second_interface_is_rejected" {
  command = plan
  module { source = "../../modules/25-vpn" }
  variables {
    enabled         = true
    peer_interfaces = { "0" = "34.1.1.1" }
  }
  expect_failures = [var.peer_interfaces]
}

run "duplicate_tunnel_addresses_are_rejected" {
  command = plan
  module { source = "../../modules/25-vpn" }
  variables {
    tunnel_inside_cidrs = {
      "gcp-0-tunnel-1" = "169.254.21.0/30"
      "gcp-0-tunnel-2" = "169.254.21.0/30"
      "gcp-1-tunnel-1" = "169.254.23.0/30"
      "gcp-1-tunnel-2" = "169.254.24.0/30"
    }
  }
  expect_failures = [var.tunnel_inside_cidrs]
}

run "missing_tunnel_secret_is_rejected" {
  command = plan
  module { source = "../../modules/25-vpn" }
  variables {
    enabled        = true
    shared_secrets = {}
  }
  expect_failures = [var.shared_secrets]
}
