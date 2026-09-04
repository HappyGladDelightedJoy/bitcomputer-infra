# Network Module에 전달된 AWS Provider의 현재 리전을 조회

data "aws_region" "current" {}

locals {
  # NAT Gateway가 없는 Private EKS 환경에서 사용하는 AWS 서비스
  interface_endpoint_services = toset([
    "bedrock-runtime",
    "ec2",
    "ec2messages", # SSM 세션의 명령 채널. ssmmessages와 별도 API라 둘 다 있어야 SSM 세션이 붙는다.
    "ecr.api",
    "ecr.dkr",
    "eks",               # bastion에서 `aws eks update-kubeconfig`로 클러스터 정보를 받을 때 사용
    "elasticfilesystem", # EFS CSI 컨트롤러가 마운트 타깃 정보를 조회할 때 사용
    "elasticloadbalancing",
    "logs", # CloudWatch Logs. Fluent Bit·컨테이너 로그 전송, RDS/MQ 로그 내보내기가 이 API를 쓴다.
    "secretsmanager",
    "sqs", # Karpenter 인터럽션 큐 폴링
    "ssm",
    "ssmmessages",
    "sts",
  ])
}

# ECR Image Layer와 Bastion의 AL2023 패키지 및 도구 파일 접근을 위한 Gateway Endpoint

# App/Data Route Table 양쪽에 연결
# AWS가 관리하는 S3 Prefix List 경로가 각 Route Table에 추가되며 인터넷 기본 경로는 생성되지 않는다.

locals {
  # Container Insights 를 켤 때만 CloudWatch 메트릭 API 엔드포인트를 더한다.
  interface_endpoint_services_effective = setunion(
    local.interface_endpoint_services,
    var.enable_cloudwatch_observability ? toset(["monitoring"]) : toset([]),
  )
}

resource "aws_vpc_endpoint" "s3" {
  vpc_id            = var.vpc_id
  service_name      = "com.amazonaws.${data.aws_region.current.region}.s3"
  vpc_endpoint_type = "Gateway"

  route_table_ids = [
    var.private_app_route_table_id,
    var.private_data_route_table_id,
  ]

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-s3-endpoint"
  })
}

# AWS 서비스별 Interface Endpoint

# 각 Private App Subnet에 Endpoint ENI를 하나씩 생성해 3개 AZ에서 사용할 수 있게 한다.
# Private DNS를 활성화하여 기존 AWS 서비스 도메인이 Endpoint 사설 IP로 해석되도록 한다.
resource "aws_vpc_endpoint" "interface" {
  for_each = local.interface_endpoint_services_effective

  vpc_id              = var.vpc_id
  service_name        = "com.amazonaws.${data.aws_region.current.region}.${each.value}"
  vpc_endpoint_type   = "Interface"
  private_dns_enabled = true

  subnet_ids = var.private_app_subnet_ids

  security_group_ids = [
    aws_security_group.vpc_endpoints.id,
  ]

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-${replace(each.value, ".", "-")}-endpoint"
  })
}
