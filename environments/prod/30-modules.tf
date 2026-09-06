# prod 환경의 VPC와 Private App/Data Subnet을 생성

# Network 모듈은 public Subnet과 NAT Gateway를 만들지 않는다.
# AWS 서비스 연결은 별도의 15-vpc-endpoints 모듈에서 구성
module "network" {
  source = "../../modules/10-network"

  name_prefix = local.name_prefix
  common_tags = local.common_tags

  vpc_cidr = var.vpc_cidr
  azs      = local.azs

  private_app_subnet_cidrs  = var.private_app_subnet_cidrs
  private_data_subnet_cidrs = var.private_data_subnet_cidrs

  eks_cluster_name = var.eks_cluster_name
}

# NAT 없이 AWS 서비스에 접근하기 위한 VPC Endpoint 구성

module "vpc_endpoints" {
  source = "../../modules/15-vpc-endpoints"

  name_prefix = local.name_prefix
  common_tags = local.common_tags

  vpc_id = module.network.vpc_id

  private_app_subnet_ids   = module.network.private_app_subnet_ids
  private_app_subnet_cidrs = module.network.private_app_subnet_cidrs

  private_app_route_table_id  = module.network.private_app_route_table_id
  private_data_route_table_id = module.network.private_data_route_table_id
}

# Data 및 Platform 모듈이 사용할 최소 Security 기반 구성
module "security" {
  source = "../../modules/20-security"

  name_prefix = local.name_prefix
  common_tags = local.common_tags

  vpc_id   = module.network.vpc_id
  vpc_cidr = module.network.vpc_cidr_block

  private_app_subnet_cidrs = module.network.private_app_subnet_cidrs

  vpc_endpoint_security_group_id = module.vpc_endpoints.security_group_id
  eks_cluster_name               = var.eks_cluster_name

  enable_bastion_cluster_access = var.enable_bastion_cluster_access

  enable_cloudfront_waf = var.enable_cloudfront

  # 기존 인증서 ARN을 전달한 경우 새 인증서를 요청하지 않는다.
  domain_name = var.acm_certificate_arn == null ? var.domain_name : ""

  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }
}

# Private App Subnet에 SSM 전용 Bastion을 생성
module "platform" {
  source = "../../modules/40-platform"

  name_prefix = local.name_prefix
  common_tags = local.common_tags

  bastion_subnet_id             = module.network.private_app_subnet_ids[0]
  bastion_security_group_id     = module.security.bastion_security_group_id
  bastion_instance_profile_name = module.security.bastion_instance_profile_name

  enable_cloudfront = var.enable_cloudfront
  alb_arn           = var.alb_arn
  waf_web_acl_arn   = module.security.waf_web_acl_arn

  manage_alb_ingress    = var.manage_alb_ingress
  alb_security_group_id = var.alb_security_group_id

  acm_certificate_arn = (
    var.acm_certificate_arn != null
    ? var.acm_certificate_arn
    : module.security.acm_certificate_arn
  )
  domain_name = var.domain_name
}

# 기존 Network와 Security 기반에 데이터 서비스를 생성
module "data" {
  source = "../../modules/30-data"

  name_prefix = local.name_prefix
  common_tags = local.common_tags

  private_data_subnet_ids = module.network.private_data_subnet_ids

  rds_security_group_id         = module.security.rds_security_group_id
  elasticache_security_group_id = module.security.elasticache_security_group_id
  amazonmq_security_group_id    = module.security.amazonmq_security_group_id
  efs_security_group_id         = module.security.efs_security_group_id

  rds_kms_key_arn = module.security.rds_kms_key_arn

  rds_engine_version         = var.rds_engine_version
  rds_parameter_group_family = var.rds_parameter_group_family
}

# eksctl로 생성한 EKS에서 사용할 Karpenter 지원 AWS 리소스
module "karpenter" {
  source = "../../modules/45-karpenter"

  name_prefix = local.name_prefix
  common_tags = local.common_tags

  cluster_name     = var.eks_cluster_name
  enable_karpenter = var.enable_karpenter
}

# AWS 관리형 Argo CD가 사용할 IAM 역할과 GitHub 연결
module "argocd" {
  source = "../../modules/47-argocd"

  name_prefix = local.name_prefix
  common_tags = local.common_tags

  cluster_name      = var.eks_cluster_name
  github_owner      = "HappyGladDelightedJoy"
  gitops_repository = "bitcomputer-gitops"

  enable_cluster_access = var.enable_argocd_cluster_access
}
