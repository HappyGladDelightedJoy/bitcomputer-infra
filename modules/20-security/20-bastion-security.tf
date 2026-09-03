# 현재 리전의 S3 Gateway Endpoint용 AWS Managed Prefix List 조회
data "aws_region" "current" {}

data "aws_prefix_list" "s3" {
  name = "com.amazonaws.${data.aws_region.current.region}.s3"
}

locals {
  bastion_data_egress = {
    rds = {
      port        = 3306
      description = "MySQL to RDS"
    }
    elasticache = {
      port        = 6379
      description = "Redis to ElastiCache"
    }
    amazonmq = {
      port        = 5671
      description = "AMQPS to AmazonMQ"
    }
  }
}

resource "aws_security_group" "bastion" {
  name        = "${var.name_prefix}-bastion-sg"
  description = "Security Group for the private SSM Bastion"
  vpc_id      = var.vpc_id

  # SSM Session Manager만 사용하므로 Ingress Rule은 만들지 않는다.
  # 필요한 목적지별 Egress Rule은 아래에서 별도로 생성
  egress = []

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-bastion-sg"
  })
}

# SSM, ECR, EKS 등 Interface Endpoint의 HTTPS 접근
resource "aws_vpc_security_group_egress_rule" "bastion_to_vpc_endpoints" {
  security_group_id            = aws_security_group.bastion.id
  referenced_security_group_id = var.vpc_endpoint_security_group_id
  description                  = "HTTPS to VPC Interface Endpoints"

  from_port   = 443
  to_port     = 443
  ip_protocol = "tcp"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-bastion-to-vpc-endpoints"
  })
}

# S3 Gateway Endpoint를 통한 패키지 및 ECR Image Layer 접근
resource "aws_vpc_security_group_egress_rule" "bastion_to_s3" {
  security_group_id = aws_security_group.bastion.id
  prefix_list_id    = data.aws_prefix_list.s3.id
  description       = "HTTPS to S3 through Gateway Endpoint"

  from_port   = 443
  to_port     = 443
  ip_protocol = "tcp"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-bastion-to-s3"
  })
}

# EKS Private API Endpoint가 배치되는 Private App Subnet 접근
resource "aws_vpc_security_group_egress_rule" "bastion_to_eks_api" {
  for_each = toset(var.private_app_subnet_cidrs)

  security_group_id = aws_security_group.bastion.id
  cidr_ipv4         = each.value
  description       = "HTTPS to EKS Private API in ${each.value}"

  from_port   = 443
  to_port     = 443
  ip_protocol = "tcp"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-bastion-to-eks-${replace(each.value, "/", "-")}"
  })
}

# VPC DNS Resolver는 VPC CIDR의 두 번째 주소를 사용
resource "aws_vpc_security_group_egress_rule" "bastion_dns_udp" {
  security_group_id = aws_security_group.bastion.id
  cidr_ipv4         = "${cidrhost(var.vpc_cidr, 2)}/32"
  description       = "DNS UDP to VPC Resolver"

  from_port   = 53
  to_port     = 53
  ip_protocol = "udp"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-bastion-dns-udp"
  })
}

resource "aws_vpc_security_group_egress_rule" "bastion_dns_tcp" {
  security_group_id = aws_security_group.bastion.id
  cidr_ipv4         = "${cidrhost(var.vpc_cidr, 2)}/32"
  description       = "DNS TCP to VPC Resolver"

  from_port   = 53
  to_port     = 53
  ip_protocol = "tcp"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-bastion-dns-tcp"
  })
}

# 운영 점검을 위한 데이터 서비스별 제한적 접근
resource "aws_vpc_security_group_egress_rule" "bastion_to_data" {
  for_each = local.bastion_data_egress

  security_group_id            = aws_security_group.bastion.id
  referenced_security_group_id = aws_security_group.data[each.key].id
  description                  = each.value.description

  from_port   = each.value.port
  to_port     = each.value.port
  ip_protocol = "tcp"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-bastion-to-${each.key}"
  })
}
