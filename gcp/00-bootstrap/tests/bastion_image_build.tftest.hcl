mock_provider "google" {}

override_resource {
  target = google_service_account.bastion_image_builder
  values = {
    name  = "projects/unit-test-project/serviceAccounts/emr-platform-image-builder@unit-test-project.iam.gserviceaccount.com"
    email = "emr-platform-image-builder@unit-test-project.iam.gserviceaccount.com"
  }
}

override_resource {
  target = google_service_account.bastion_image_vm
  values = {
    name  = "projects/unit-test-project/serviceAccounts/emr-platform-image-vm@unit-test-project.iam.gserviceaccount.com"
    email = "emr-platform-image-vm@unit-test-project.iam.gserviceaccount.com"
  }
}

variables {
  project_id                    = "unit-test-project"
  bastion_image_build_operators = ["group:platform@example.invalid"]
}

run "isolated_bastion_image_build_boundary" {
  command = apply

  assert {
    condition = (
      google_compute_network.bastion_image.auto_create_subnetworks == false &&
      google_compute_network.bastion_image.delete_default_routes_on_create &&
      google_compute_network.bastion_image.routing_mode == "REGIONAL"
    )
    error_message = "Bastion 이미지 빌드는 기본 라우트가 없는 별도 custom VPC를 사용해야 합니다."
  }

  assert {
    condition = (
      google_compute_subnetwork.bastion_image.network == google_compute_network.bastion_image.id &&
      google_compute_subnetwork.bastion_image.region == "asia-northeast3" &&
      google_compute_subnetwork.bastion_image.ip_cidr_range == "10.250.0.0/26" &&
      google_compute_subnetwork.bastion_image.private_ip_google_access == false
    )
    error_message = "빌드 subnet은 전용 VPC에 속하고 Google API 우회 egress를 자동 허용하지 않아야 합니다."
  }

  assert {
    condition = (
      google_compute_firewall.bastion_image_iap.direction == "INGRESS" &&
      toset(google_compute_firewall.bastion_image_iap.source_ranges) == toset(["35.235.240.0/20"]) &&
      one(google_compute_firewall.bastion_image_iap.allow).protocol == "tcp" &&
      toset(one(google_compute_firewall.bastion_image_iap.allow).ports) == toset(["22"]) &&
      toset(google_compute_firewall.bastion_image_iap.target_service_accounts) == toset([google_service_account.bastion_image_vm.email])
    )
    error_message = "임시 빌드 VM은 전용 VM SA를 대상으로 IAP SSH만 받아야 합니다."
  }

  assert {
    condition = (
      google_compute_firewall.bastion_image_deny_egress.direction == "EGRESS" &&
      google_compute_firewall.bastion_image_deny_egress.priority == 65534 &&
      toset(google_compute_firewall.bastion_image_deny_egress.destination_ranges) == toset(["0.0.0.0/0"]) &&
      one(google_compute_firewall.bastion_image_deny_egress.deny).protocol == "all" &&
      toset(google_compute_firewall.bastion_image_deny_egress.target_service_accounts) == toset([google_service_account.bastion_image_vm.email])
    )
    error_message = "빌드 VM은 NAT·인터넷·Google API 일반 egress를 갖지 않아야 합니다."
  }

  assert {
    condition = (
      google_service_account.bastion_image_builder.account_id == "emr-platform-image-builder" &&
      google_service_account.bastion_image_vm.account_id == "emr-platform-image-vm" &&
      google_service_account.bastion_image_builder.email != google_service_account.bastion_image_vm.email
    )
    error_message = "Packer 실행 주체와 임시 VM 신원은 분리해야 합니다."
  }

  assert {
    condition = (
      google_service_account_iam_member.bastion_image_vm_act_as.role == "roles/iam.serviceAccountUser" &&
      google_service_account_iam_member.bastion_image_vm_act_as.member == "serviceAccount:${google_service_account.bastion_image_builder.email}" &&
      google_service_account_iam_member.bastion_image_operator["group:platform@example.invalid"].role == "roles/iam.serviceAccountTokenCreator"
    )
    error_message = "빌드 주체는 임시 VM SA만 actAs하고 운영자는 단기 가장으로 실행해야 합니다."
  }

  assert {
    condition = (
      toset([for grant in google_project_iam_member.bastion_image_builder : grant.role]) == toset([
        "roles/compute.instanceAdmin.v1",
        "roles/compute.osAdminLogin",
        "roles/compute.storageAdmin",
        "roles/iap.tunnelResourceAccessor",
      ])
    )
    error_message = "Packer 주체는 공식 빌더에 필요한 Compute·Image·OS Login·IAP 권한만 사용해야 합니다."
  }

  assert {
    condition = (
      output.bastion_image_build.network == google_compute_network.bastion_image.id &&
      output.bastion_image_build.subnetwork == google_compute_subnetwork.bastion_image.id &&
      output.bastion_image_build.builder_service_account == google_service_account.bastion_image_builder.email &&
      output.bastion_image_build.vm_service_account == google_service_account.bastion_image_vm.email
    )
    error_message = "Packer var-file을 작성할 검증 가능한 bootstrap 출력이 필요합니다."
  }
}

run "reject_public_or_operating_network_inputs" {
  command = plan

  variables {
    bastion_image_build_subnet_cidr = "0.0.0.0/0"
    bastion_image_build_zone        = "us-central1-a"
  }

  expect_failures = [
    var.bastion_image_build_subnet_cidr,
    var.bastion_image_build_zone,
  ]
}
