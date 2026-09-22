mock_provider "google" {}

variables {
  project_id       = "unit-test-project"
  bastion_image    = "projects/unit-images/global/images/bastion-v1"
  operator_members = ["group:operators@example.invalid"]
}

run "pilot_light_dms_is_opt_in" {
  command = plan
  assert {
    condition     = output.handoff.dms == null
    error_message = "DMS는 입력과 연결 준비 전 자동으로 생성되면 안 됩니다."
  }
}

run "replicating_requires_verified_connectivity" {
  command = plan
  variables { dms_lifecycle_phase = "REPLICATING" }
  expect_failures = [var.dms_lifecycle_phase]
}

run "dms_replica_disables_automated_backup" {
  command = plan
  variables {
    sql_enabled     = true
    vpn_enabled     = true
    aws_cidrs       = ["10.0.0.0/16"]
    peer_interfaces = { "0" = "203.0.113.10", "1" = "203.0.113.11" }
    tunnels = {
      aws-a = {
        gateway_interface = 0
        peer_interface    = 0
        local_bgp_ip      = "169.254.10.1"
        peer_bgp_ip       = "169.254.10.2"
        bgp_cidr          = "169.254.10.0/30"
        peer_asn          = 64512
      }
      aws-b = {
        gateway_interface = 1
        peer_interface    = 1
        local_bgp_ip      = "169.254.11.1"
        peer_bgp_ip       = "169.254.11.2"
        bgp_cidr          = "169.254.11.0/30"
        peer_asn          = 64512
      }
    }
    shared_secrets = {
      aws-a = "TEST-ONLY-SECRET-A"
      aws-b = "TEST-ONLY-SECRET-B"
    }
    dms_enabled = true
    external_source = {
      host           = "10.0.21.151"
      username       = "emr_gcp_dms"
      ca_certificate = "-----BEGIN CERTIFICATE-----\nTEST\n-----END CERTIFICATE-----"
    }
    replication_password      = "TEST-ONLY-PASSWORD"
    dms_connectivity_verified = true
    dms_lifecycle_phase       = "REPLICATING"
  }

  assert {
    condition = (
      output.handoff.sql.role == "replica" &&
      output.handoff.dms.desired_state == "RUNNING"
    )
    error_message = "REPLICATING 단계는 Cloud SQL replica 역할과 실행 중 DMS 작업을 함께 선언해야 합니다."
  }
}

run "promoted_destination_restores_primary_backup_policy" {
  command = plan
  variables {
    sql_enabled     = true
    vpn_enabled     = true
    aws_cidrs       = ["10.0.0.0/16"]
    peer_interfaces = { "0" = "203.0.113.10", "1" = "203.0.113.11" }
    tunnels = {
      aws-a = {
        gateway_interface = 0
        peer_interface    = 0
        local_bgp_ip      = "169.254.10.1"
        peer_bgp_ip       = "169.254.10.2"
        bgp_cidr          = "169.254.10.0/30"
        peer_asn          = 64512
      }
      aws-b = {
        gateway_interface = 1
        peer_interface    = 1
        local_bgp_ip      = "169.254.11.1"
        peer_bgp_ip       = "169.254.11.2"
        bgp_cidr          = "169.254.11.0/30"
        peer_asn          = 64512
      }
    }
    shared_secrets = {
      aws-a = "TEST-ONLY-SECRET-A"
      aws-b = "TEST-ONLY-SECRET-B"
    }
    dms_enabled = true
    external_source = {
      host           = "10.0.21.151"
      username       = "emr_gcp_dms"
      ca_certificate = "-----BEGIN CERTIFICATE-----\nTEST\n-----END CERTIFICATE-----"
    }
    replication_password      = "TEST-ONLY-PASSWORD"
    dms_connectivity_verified = true
    dms_lifecycle_phase       = "PROMOTED"
  }

  assert {
    condition = (
      output.handoff.sql.role == "primary" &&
      output.handoff.dms.desired_state == "RUNNING"
    )
    error_message = "승격 후에는 DMS 작업을 되감지 않고 Cloud SQL primary 백업 정책을 복구해야 합니다."
  }
}
