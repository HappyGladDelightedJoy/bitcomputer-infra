# Bastion AMI 를 EC2 Image Builder 로 굽는다.
#
# prod VPC 에는 NAT 가 없어 Bastion 이 인터넷에서 도구를 받을 수 없다. 예전에는
# 번들을 S3 에 올리고 SSM association 으로 설치했는데, 구축마다 IAM 전파 전에
# association 이 먼저 돌아 Failed 가 났고, AL2023 AMI 가 갱신될 때마다 Bastion
# 교체 계획이 나와 CI apply(삭제 차단)를 막았다. 도구를 AMI 에 구워 두면 둘 다
# 사라진다 - prod 는 고정된 AMI ID 하나만 받는다.
#
# 이 층에 두는 이유: AMI 는 prod 철거에서 살아남아야 한다. prod state 가 만들면
# destroy 때 같이 지워진다.
#
# 굽는 동안만 인터넷이 필요하다. 전용 VPC 를 두고 퍼블릭 서브넷 + IGW 로 받는다.
# prod·dev VPC 와 피어링하지 않는다. 인바운드는 없고 아웃바운드는 443 만 연다.
# 인터페이스 엔드포인트로 막으면 상시 요금이 붙는데, 여기서 쓰는 시간은 한 달에
# 한 시간 남짓이다.

locals {
  bastion_tools = jsondecode(file("${path.module}/../deployment/bastion-tools.json")).tools

  # 도구마다 받기 -> 업스트림 체크섬 검증 -> 설치. 체크섬이 틀리면 set -e 로 멈추고
  # 이미지가 만들어지지 않는다(terminate_instance_on_failure).
  bastion_tool_install = {
    kubectl = [
      "curl -fsSL --retry 3 -o \"$work/kubectl\" '${local.bastion_tools.kubectl.url}'",
      "printf '%s  %s\\n' '${local.bastion_tools.kubectl.sha256}' \"$work/kubectl\" | sha256sum -c -",
      "install -m 0755 \"$work/kubectl\" /usr/local/bin/kubectl",
    ]
    helm = [
      "curl -fsSL --retry 3 -o \"$work/helm.tar.gz\" '${local.bastion_tools.helm.url}'",
      "printf '%s  %s\\n' '${local.bastion_tools.helm.sha256}' \"$work/helm.tar.gz\" | sha256sum -c -",
      "tar -xzf \"$work/helm.tar.gz\" -C \"$work\" '${local.bastion_tools.helm.member}'",
      "install -m 0755 \"$work/${local.bastion_tools.helm.member}\" /usr/local/bin/helm",
    ]
    eksctl = [
      "curl -fsSL --retry 3 -o \"$work/eksctl.tar.gz\" '${local.bastion_tools.eksctl.url}'",
      "printf '%s  %s\\n' '${local.bastion_tools.eksctl.sha256}' \"$work/eksctl.tar.gz\" | sha256sum -c -",
      "tar -xzf \"$work/eksctl.tar.gz\" -C \"$work\" '${local.bastion_tools.eksctl.member}'",
      "install -m 0755 \"$work/${local.bastion_tools.eksctl.member}\" /usr/local/bin/eksctl",
    ]
    awscli = [
      "curl -fsSL --retry 3 -o \"$work/awscli.zip\" '${local.bastion_tools.awscli.url}'",
      "printf '%s  %s\\n' '${local.bastion_tools.awscli.sha256}' \"$work/awscli.zip\" | sha256sum -c -",
      "unzip -q \"$work/awscli.zip\" -d \"$work\"",
      "\"$work/aws/install\" --install-dir /usr/local/aws-cli --bin-dir /usr/local/bin --update",
    ]
  }

  # 굽는 인스턴스와 테스트 인스턴스가 같은 검사를 돈다. 하나라도 없으면 실패.
  bastion_tool_checks = [
    "/usr/local/bin/kubectl version --client=true",
    "/usr/local/bin/helm version --short",
    "/usr/local/bin/eksctl version",
    "/usr/local/bin/aws --version",
  ]

  # yamlencode 는 1.0 을 1 로 쓴다. 문서 스키마 버전은 1.0 이어야 해서 머리만 문자열로 붙인다.
  bastion_component = "schemaVersion: 1.0\n${yamlencode({
    name        = "${var.project_name}-bastion-tools"
    description = "kubectl, helm, eksctl, AWS CLI pinned by deployment/bastion-tools.json"
    phases = [
      {
        name = "build"
        steps = [{
          name   = "InstallPinnedTools"
          action = "ExecuteBash"
          inputs = {
            commands = concat(
              [
                "set -euo pipefail",
                "dnf install -y unzip tar",
                "work=$(mktemp -d)",
              ],
              flatten([for tool in ["kubectl", "helm", "eksctl", "awscli"] : local.bastion_tool_install[tool]]),
              ["rm -rf \"$work\""],
            )
          }
        }]
      },
      {
        name = "validate"
        steps = [{
          name   = "ToolsPresent"
          action = "ExecuteBash"
          inputs = { commands = concat(["set -euo pipefail"], local.bastion_tool_checks) }
        }]
      },
      {
        name = "test"
        steps = [{
          name   = "ToolsRunOnFreshInstance"
          action = "ExecuteBash"
          inputs = { commands = concat(["set -euo pipefail"], local.bastion_tool_checks) }
        }]
      },
    ]
  })}"

  # 컴포넌트와 레시피는 버전이 불변이다. 내용이 바뀌면 이름을 바꿔 새로 만들고
  # 파이프라인만 새 레시피를 가리키게 한다.
  bastion_component_digest = substr(sha256(local.bastion_component), 0, 12)
  bastion_recipe_digest = substr(sha256(jsonencode({
    component = local.bastion_component_digest
    parent    = local.bastion_parent_image
    volume    = 20
  })), 0, 12)

  # x.x.x 는 AWS 가 관리하는 AL2023 이미지의 최신 버전을 뜻한다. 파이프라인은
  # 이 부모가 갱신됐을 때만 스케줄에 맞춰 다시 굽는다.
  bastion_parent_image = "arn:${data.aws_partition.current.partition}:imagebuilder:${var.aws_region}:aws:image/amazon-linux-2023-x86/x.x.x"
}

data "aws_partition" "current" {}

data "aws_availability_zones" "bastion_image" {
  state = "available"
}

# AMI 스냅샷은 AWS 관리형 키로 암호화한다. prod 의 고객 관리형 키는 철거할 때마다
# 삭제 대기로 넘어가서, 그 키로 암호화한 AMI 는 다음 구축에서 부팅하지 못한다.
data "aws_kms_alias" "ebs" {
  name = "alias/aws/ebs"
}

resource "aws_vpc" "bastion_image" {
  cidr_block           = "10.250.0.0/24"
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "${var.project_name}-bastion-image"
  }
}

resource "aws_internet_gateway" "bastion_image" {
  vpc_id = aws_vpc.bastion_image.id

  tags = {
    Name = "${var.project_name}-bastion-image"
  }
}

resource "aws_subnet" "bastion_image" {
  vpc_id                  = aws_vpc.bastion_image.id
  cidr_block              = "10.250.0.0/26"
  availability_zone       = data.aws_availability_zones.bastion_image.names[0]
  map_public_ip_on_launch = true

  tags = {
    Name = "${var.project_name}-bastion-image-public"
  }
}

resource "aws_route_table" "bastion_image" {
  vpc_id = aws_vpc.bastion_image.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.bastion_image.id
  }

  tags = {
    Name = "${var.project_name}-bastion-image"
  }
}

resource "aws_route_table_association" "bastion_image" {
  subnet_id      = aws_subnet.bastion_image.id
  route_table_id = aws_route_table.bastion_image.id
}

# 기본 보안 그룹은 규칙을 전부 비워 둔다. 쓰는 곳이 없어야 한다.
resource "aws_default_security_group" "bastion_image" {
  vpc_id = aws_vpc.bastion_image.id
}

resource "aws_security_group" "bastion_image" {
  name        = "${var.project_name}-bastion-image"
  description = "Image Builder build and test instances: HTTPS egress only"
  vpc_id      = aws_vpc.bastion_image.id

  tags = {
    Name = "${var.project_name}-bastion-image"
  }
}

resource "aws_vpc_security_group_egress_rule" "bastion_image_https" {
  security_group_id = aws_security_group.bastion_image.id
  description       = "Package repositories, tool upstreams, SSM and Image Builder endpoints"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_iam_role" "bastion_image" {
  name = "${var.project_name}-bastion-image-builder"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "bastion_image" {
  for_each = toset([
    "arn:${data.aws_partition.current.partition}:iam::aws:policy/EC2InstanceProfileForImageBuilder",
    "arn:${data.aws_partition.current.partition}:iam::aws:policy/AmazonSSMManagedInstanceCore",
  ])

  role       = aws_iam_role.bastion_image.name
  policy_arn = each.value
}

resource "aws_iam_instance_profile" "bastion_image" {
  name = "${var.project_name}-bastion-image-builder"
  role = aws_iam_role.bastion_image.name
}

resource "aws_imagebuilder_component" "bastion_tools" {
  name     = "${var.project_name}-bastion-tools-${local.bastion_component_digest}"
  platform = "Linux"
  version  = "1.0.0"
  data     = local.bastion_component

  supported_os_versions = ["Amazon Linux 2023"]

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_imagebuilder_image_recipe" "bastion" {
  name         = "${var.project_name}-bastion-${local.bastion_recipe_digest}"
  parent_image = local.bastion_parent_image
  version      = "1.0.0"

  component {
    component_arn = aws_imagebuilder_component.bastion_tools.arn
  }

  block_device_mapping {
    device_name = "/dev/xvda"

    ebs {
      volume_size           = 20
      volume_type           = "gp3"
      encrypted             = true
      kms_key_id            = data.aws_kms_alias.ebs.target_key_arn
      delete_on_termination = true
    }
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_imagebuilder_infrastructure_configuration" "bastion" {
  name                          = "${var.project_name}-bastion"
  instance_profile_name         = aws_iam_instance_profile.bastion_image.name
  instance_types                = ["t3.medium"]
  subnet_id                     = aws_subnet.bastion_image.id
  security_group_ids            = [aws_security_group.bastion_image.id]
  terminate_instance_on_failure = true

  instance_metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  depends_on = [aws_route_table_association.bastion_image]
}

resource "aws_imagebuilder_distribution_configuration" "bastion" {
  name = "${var.project_name}-bastion"

  distribution {
    region = var.aws_region

    ami_distribution_configuration {
      name        = "${var.project_name}-bastion-{{ imagebuilder:buildDate }}"
      description = "Bastion with pinned kubectl, helm, eksctl and AWS CLI"

      ami_tags = {
        Name        = "${var.project_name}-bastion"
        Role        = "bastion"
        ToolsDigest = local.bastion_component_digest
      }
    }
  }
}

resource "aws_imagebuilder_image_pipeline" "bastion" {
  name                             = "${var.project_name}-bastion"
  description                      = "Bastion AMI with pinned cluster tools"
  image_recipe_arn                 = aws_imagebuilder_image_recipe.bastion.arn
  infrastructure_configuration_arn = aws_imagebuilder_infrastructure_configuration.bastion.arn
  distribution_configuration_arn   = aws_imagebuilder_distribution_configuration.bastion.arn
  enhanced_image_metadata_enabled  = true

  image_tests_configuration {
    image_tests_enabled = true
    timeout_minutes     = 60
  }

  # 매달 1일에 확인하고, 부모 AL2023 이 갱신됐을 때만 굽는다. 보안 패치가 이 경로로
  # 들어온다. 새 AMI 가 생겨도 prod 는 prod.json 에 고정한 ID 를 계속 쓴다.
  schedule {
    schedule_expression                = "cron(0 0 1 * ? *)"
    pipeline_execution_start_condition = "EXPRESSION_MATCH_AND_DEPENDENCY_UPDATES_AVAILABLE"
  }
}
