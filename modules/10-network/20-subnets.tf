locals {
  # 각 AZ와 해당 AZ에 생성할 Private App Subnet CIDR을 연결
  # AZ를 키로 사용하여 Terraform State의 리소스 주소를 안정적으로 유지
  private_app_subnets = {
    for index, az in var.azs : az => {
      cidr = var.private_app_subnet_cidrs[index]
    }
  }

  # 각 AZ와 해당 AZ에 생성할 Private Data Subnet CIDR을 연결한다.
  private_data_subnets = {
    for index, az in var.azs : az => {
      cidr = var.private_data_subnet_cidrs[index]
    }
  }
}

# EKS Worker Node가 배치될 Private App Subnet
resource "aws_subnet" "private_app" {
  for_each = local.private_app_subnets

  vpc_id            = aws_vpc.main.id
  cidr_block        = each.value.cidr
  availability_zone = each.key

  # 인스턴스와 EKS Node에 Public IPv4가 자동 할당되지 않도록 명시
  map_public_ip_on_launch = false

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-private-app-${each.key}"

    # AWS Load Balancer Controller가 Internal ALB를 생성할 Private Subnet으로 탐색할 수 있게 하는 역할 태그
    "kubernetes.io/role/internal-elb" = "1"

    # eksctl이 기존 Subnet을 클러스터에 받아들일 때 이 태그를 요구한다.
    "kubernetes.io/cluster/${var.cluster_name}" = "shared"

    # Karpenter EC2NodeClass의 subnetSelectorTerms가 이 태그로 Subnet을 찾는다.
    "karpenter.sh/discovery" = var.cluster_name
  })
}

# RDS, ElastiCache, Amazon MQ와 EFS Mount Target이 배치될 Private Data Subnet
resource "aws_subnet" "private_data" {
  for_each = local.private_data_subnets

  vpc_id            = aws_vpc.main.id
  cidr_block        = each.value.cidr
  availability_zone = each.key

  # Data Subnet에서도 Public IPv4 자동 할당을 허용하지 않는다.
  map_public_ip_on_launch = false

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-private-data-${each.key}"
  })
}
