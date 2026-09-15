# Interface VPC Endpoint의 Network Interface에 연결할 전용 Security Group

# EKS Node, Pod 및 SSM Bastion이 위치하는 Private App Subnet에서 시작하는 HTTPS 요청만 허용
# Private Data Subnet에서는 직접 접근을 허용하지 않는다.

resource "aws_security_group" "vpc_endpoints" {
  name        = "${var.name_prefix}-vpc-endpoints-sg"
  description = "Allow HTTPS from Private App Subnets to VPC Interface Endpoints"
  vpc_id      = var.vpc_id

  # 별도의 Egress Rule을 만들지 않는다.
  # Security Group은 Stateful이므로 허용된 요청의 응답 트래픽은 통과
  egress = []

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-vpc-endpoints-sg"
  })
}

# Private App Subnet 3개의 CIDR에서 Endpoint HTTPS 포트로 들어오는 통신 허용
resource "aws_vpc_security_group_ingress_rule" "vpc_endpoints_https" {
  for_each = toset(var.private_app_subnet_cidrs)

  security_group_id = aws_security_group.vpc_endpoints.id
  description       = "HTTPS from Private App Subnet ${each.value}"

  cidr_ipv4   = each.value
  from_port   = 443
  to_port     = 443
  ip_protocol = "tcp"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-vpc-endpoints-https-${replace(each.value, "/", "-")}"
  })
}

# Datadog PrivateLink Endpoint 전용 Security Group
#
# AWS 서비스 Endpoint SG 와 나눈다. 외부 SaaS 로 나가는 경로라 따로 끄거나 좁힐 수 있어야 한다.
# SG-for-pods 가 아직 없어 Private App Subnet CIDR 의 HTTPS 를 허용한다.
resource "aws_security_group" "datadog_vpce" {
  count = var.enable_datadog_privatelink ? 1 : 0

  name        = "${var.name_prefix}-datadog-vpce"
  description = "Allow HTTPS from Private App Subnets to Datadog PrivateLink Endpoints"
  vpc_id      = var.vpc_id

  egress = []

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-datadog-vpce"
  })
}

resource "aws_vpc_security_group_ingress_rule" "datadog_vpce_https" {
  for_each = var.enable_datadog_privatelink ? toset(var.private_app_subnet_cidrs) : toset([])

  security_group_id = aws_security_group.datadog_vpce[0].id
  description       = "HTTPS from Private App Subnet ${each.value}"

  cidr_ipv4   = each.value
  from_port   = 443
  to_port     = 443
  ip_protocol = "tcp"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-datadog-vpce-https-${replace(each.value, "/", "-")}"
  })
}
