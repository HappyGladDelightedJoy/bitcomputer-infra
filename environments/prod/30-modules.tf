# prod 환경의 VPC와 Private App/Data Subnet을 생성

# Network 모듈은 public Subnet과 NAT Gateway를 만들지 않는다.
# AWS 서비스 연결은 별도의 15-vpc-endpoints 모듈에서 구성
module "network" {
  source = "../../modules/10-network"

  name_prefix = local.name_prefix
  common_tags = local.common_tags

  vpc_cidr         = var.vpc_cidr
  azs              = local.azs
  eks_cluster_name = var.cluster_name

  private_app_subnet_cidrs  = var.private_app_subnet_cidrs
  private_data_subnet_cidrs = var.private_data_subnet_cidrs
}

# NAT 없이 AWS 서비스에 접근하기 위한 VPC Endpoint 구성

module "vpc_endpoints" {
  source = "../../modules/15-vpc-endpoints"

  name_prefix = local.name_prefix
  common_tags = local.common_tags

  vpc_id = module.network.vpc_id

  private_app_subnet_ids   = module.network.private_app_subnet_ids
  private_app_subnet_cidrs = module.network.private_app_subnet_cidrs

  enable_cloudwatch_observability = var.enable_cloudwatch_observability

  private_app_route_table_id  = module.network.private_app_route_table_id
  private_data_route_table_id = module.network.private_data_route_table_id
}

# SG · IAM(Bastion) · KMS(RDS) · WAF(CloudFront용) · ACM(선택) 구성
#
# WAF와 ACM은 us-east-1에서만 만들 수 있어(10-providers.tf 주석 참고) 이 모듈에
# aws.us_east_1 provider alias를 넘긴다.
module "security" {
  source = "../../modules/20-security"

  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }

  name_prefix = local.name_prefix
  common_tags = local.common_tags

  vpc_id                   = module.network.vpc_id
  private_app_subnet_cidrs = module.network.private_app_subnet_cidrs

  vpc_cidr                       = var.vpc_cidr
  vpc_endpoint_security_group_id = module.vpc_endpoints.security_group_id
  eks_cluster_name               = var.cluster_name
  domain_name                    = var.domain_name
}

# RDS · EFS · S3(로그·X-Ray) · ElastiCache · AmazonMQ · AWS Backup
#
# 대부분의 입력은 모듈 기본값이 이미 prod 목표값이라 여기서는 이 환경에서만
# 정해지는 값(서브넷 · SG · KMS 키)만 넘긴다.
module "data" {
  source = "../../modules/30-data"

  name_prefix = local.name_prefix
  common_tags = local.common_tags

  vpc_id                        = module.network.vpc_id
  private_data_subnet_ids       = module.network.private_data_subnet_ids
  rds_security_group_id         = module.security.rds_security_group_id
  elasticache_security_group_id = module.security.elasticache_security_group_id
  amazonmq_security_group_id    = module.security.amazonmq_security_group_id
  efs_security_group_id         = module.security.efs_security_group_id
  rds_kms_key_arn               = module.security.rds_kms_key_arn
}

# Bastion과 CloudFront.
#
# CloudFront는 enable_cloudfront=false가 기본이다 - ALB가 Gateway API
# 컨트롤러로 생긴 뒤에야 alb_arn을 채워 켤 수 있다(3단계 apply. 루트 README 참고).
module "platform" {
  source = "../../modules/40-platform"

  name_prefix = local.name_prefix
  common_tags = local.common_tags

  bastion_subnet_id             = module.network.private_app_subnet_ids[0]
  bastion_security_group_id     = module.security.bastion_security_group_id
  bastion_instance_profile_name = module.security.bastion_instance_profile_name
  bastion_role_arn              = module.security.bastion_role_arn
  cluster_name                  = var.cluster_name
  enable_bastion_cluster_access = var.enable_bastion_cluster_access

  enable_cloudfront   = var.enable_cloudfront
  alb_arn             = var.alb_arn
  waf_web_acl_arn     = module.security.waf_web_acl_arn
  acm_certificate_arn = module.security.acm_certificate_arn
  domain_name         = var.domain_name
}

# Karpenter 컨트롤러/노드 IAM과 인터럽션 큐.
#
# enable_karpenter=false가 기본이다 - eksctl로 클러스터를 만들기 전에는
# OIDC Provider를 조회할 대상이 없다(모듈 내부에서 count로 게이팅한다).
module "karpenter" {
  source = "../../modules/45-karpenter"

  name_prefix = local.name_prefix
  common_tags = local.common_tags

  cluster_name     = var.cluster_name
  enable_karpenter = var.enable_karpenter

  enable_cloudwatch_observability = var.enable_cloudwatch_observability
}

# EKS Capability for Argo CD 가 쓰는 AWS 자원 - Capability Role · GitHub
# CodeConnections · access entry 정책.
#
# 역할과 connection 은 클러스터 없이도 만들 수 있어 게이팅하지 않는다.
# access entry 정책(enable_argocd_cluster_access)만 capability 가 ACTIVE 가 된
# 뒤에 켠다 - access entry 는 eksctl create capability 가 만들기 때문이다.
module "argocd" {
  source = "../../modules/47-argocd"

  name_prefix = local.name_prefix
  common_tags = local.common_tags

  cluster_name          = var.cluster_name
  enable_cluster_access = var.enable_argocd_cluster_access
}
