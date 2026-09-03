# Network 모듈에서 사용하는 기본 VPC

# Public Subnet과 NAT Gateway는 생성하지 않는다.
# 이후 생성할 Private App/Data Subnet과 VPC Endpoint가 모두 이 VPC에 속한다.
resource "aws_vpc" "main" {
  cidr_block = var.vpc_cidr

  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-vpc"
  })
}
