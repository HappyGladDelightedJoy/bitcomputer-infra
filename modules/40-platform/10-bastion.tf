# 00-bootstrap 의 Image Builder 가 도구(kubectl · helm · eksctl · AWS CLI)를 구워 둔 AMI.
# 최신 AL2023 을 따라가지 않고 고정한 ID 를 쓴다 - AMI 가 갱신될 때마다 Bastion 교체
# 계획이 나와 삭제를 막는 CI apply 가 멈추던 문제를 없앤다. 이 계정 소유이고 Bastion
# 파이프라인이 구운 이미지인지 plan 에서 확인한다.
data "aws_ami" "bastion" {
  owners = ["self"]

  filter {
    name   = "image-id"
    values = [var.bastion_ami_id]
  }

  filter {
    name   = "state"
    values = ["available"]
  }

  lifecycle {
    postcondition {
      condition     = lookup(self.tags, "Role", "") == "bastion"
      error_message = "bastion_ami_id must be an image baked by the 00-bootstrap Bastion pipeline (tag Role=bastion)."
    }
  }
}

resource "aws_instance" "bastion" {
  ami           = data.aws_ami.bastion.id
  instance_type = "t3.medium"
  subnet_id     = var.bastion_subnet_id

  associate_public_ip_address = false

  vpc_security_group_ids = [
    var.bastion_security_group_id,
  ]

  iam_instance_profile = var.bastion_instance_profile_name

  # User Data 변경 시 기존 인스턴스를 유지하지 않고 교체한다.
  user_data_replace_on_change = true

  user_data = <<-EOT
    #!/bin/bash
    set -euo pipefail

    systemctl enable --now amazon-ssm-agent
  EOT

  # Instance Metadata Service는 IMDSv2만 허용
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
    instance_metadata_tags      = "disabled"
  }

  root_block_device {
    volume_type           = "gp3"
    volume_size           = 20
    encrypted             = true
    delete_on_termination = true
  }

  volume_tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-bastion-root"
  })

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-bastion"
  })

  lifecycle {
    create_before_destroy = true
  }
}
