# prod 환경의 VPC와 Private App/Data Subnet을 생성

# Network 모듈은 public Subnet과 NAT Gateway를 만들지 않는다.
# AWS 서비스 연결용 VPC Endpoint와 라우팅은 후속 단계에서 추가
module "network" {
  source = "../../modules/10-network"

  name_prefix = local.name_prefix
  common_tags = local.common_tags

  vpc_cidr = var.vpc_cidr
  azs      = local.azs

  private_app_subnet_cidrs  = var.private_app_subnet_cidrs
  private_data_subnet_cidrs = var.private_data_subnet_cidrs
}
