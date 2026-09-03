# Bastion이 뜰 최신 공식 AL2023 AMI.
#
# 버전을 코드에 고정하지 않고 SSM Public Parameter로 항상 최신 값을 받는다.
# insecure_value를 쓰는 이유는 이 파라미터 데이터 소스의 value 속성이
# 파라미터 타입과 무관하게 항상 sensitive로 표시되기 때문이다(AWS Provider의
# 알려진 동작) - AMI ID는 원래 비밀이 아니고, ami 인자에 sensitive 값을 그대로
# 넣으면 plan에 계속 "known after apply"로 표시되는 등 불편이 생긴다.
data "aws_ssm_parameter" "al2023" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

# SSM Session Manager로만 접속한다. 공인 IP도, 인바운드 규칙도 없다
# (Security Group은 20-security 모듈의 bastion_sg 를 그대로 받는다).
#
# **user_data는 SSM Agent 재확인 외에 아무것도 설치하지 않는다.** 이 서브넷에는
# NAT도, git·kubectl·helm·eksctl을 받을 인터넷 경로도 없다 - dnf install도
# GitHub·dl.k8s.io에서 바이너리를 받는 curl도 여기서는 실패한다. 도구 설치는
# 이 모듈 README의 수동 절차를 따른다.
resource "aws_instance" "bastion" {
  ami           = data.aws_ssm_parameter.al2023.insecure_value
  instance_type = "t3.medium"
  subnet_id     = var.private_app_subnet_id

  vpc_security_group_ids = [var.bastion_sg_id]
  iam_instance_profile   = var.bastion_instance_profile_name

  # Private App Subnet은 map_public_ip_on_launch = false 이지만, 인스턴스
  # 레벨에서도 명시해 서브넷 설정에 우연히 기대는 일이 없게 한다.
  associate_public_ip_address = false

  root_block_device {
    volume_type = "gp3"
    volume_size = 20
    encrypted   = true
  }

  # IMDSv2 강제. SSRF로 인스턴스 프로파일 자격증명이 새는 경로를 막는다.
  metadata_options {
    http_tokens = "required"
  }

  user_data = <<-EOT
    #!/bin/bash
    # AL2023 AMI에는 SSM Agent가 이미 설치·구동돼 있다. 재확인만 한다.
    #
    # git·jq·kubectl(${var.cluster_name} 클러스터 버전)·helm·eksctl 설치와
    # `aws eks update-kubeconfig --name ${var.cluster_name}` 실행은 운영자가
    # SSM 세션에 접속해 손으로 한다 - 이 모듈 README를 본다.
    systemctl enable --now amazon-ssm-agent
  EOT

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-bastion"
  })
}
