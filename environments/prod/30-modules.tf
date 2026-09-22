# prod 환경의 VPC와 Private App/Data Subnet을 생성

# Network 모듈은 public Subnet과 NAT Gateway를 만들지 않는다.
# AWS 서비스 연결은 별도의 15-vpc-endpoints 모듈에서 구성
module "network" {
  source = "../../modules/10-network"

  name_prefix = local.name_prefix
  common_tags = local.common_tags

  vpc_cidr         = var.vpc_cidr
  azs              = local.azs
  eks_cluster_name = var.eks_cluster_name

  private_app_subnet_cidrs  = var.private_app_subnet_cidrs
  private_data_subnet_cidrs = var.private_data_subnet_cidrs

  # 거부된 흐름만 CloudWatch Logs 로 보낸다. 켜는 스위치는 관측 파이프라인과 같다.
  enable_flow_logs = var.enable_observability_pipeline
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

  # Datadog 교차 리전 PrivateLink 는 AZ ID 로 서브넷을 고른다. 이름 순서는 network 와 같다.
  enable_datadog_privatelink = var.enable_datadog_privatelink
  private_app_subnet_azs     = local.azs

  private_app_route_table_id  = module.network.private_app_route_table_id
  private_data_route_table_id = module.network.private_data_route_table_id
}

# SG · IAM(Bastion) · KMS(RDS) · WAF(CloudFront용) · ACM(선택) 구성
#
# WAF와 ACM은 us-east-1에서만 만들 수 있어(10-providers.tf 주석 참고) 이 모듈에
# aws.us_east_1 provider alias를 넘긴다.
module "security" {
  source = "../../modules/20-security"

  name_prefix = local.name_prefix
  common_tags = local.common_tags

  vpc_id                   = module.network.vpc_id
  private_app_subnet_cidrs = module.network.private_app_subnet_cidrs

  vpc_cidr                       = var.vpc_cidr
  vpc_endpoint_security_group_id = module.vpc_endpoints.security_group_id
  eks_cluster_name               = var.eks_cluster_name

  enable_bastion_cluster_access = var.enable_bastion_cluster_access
  rds_replication_cidrs         = var.enable_gcp_vpn ? var.gcp_replication_cidrs : []
  efs_failback_cidrs            = var.enable_gcp_vpn ? var.gcp_file_failback_cidrs : []

  enable_cloudfront_waf  = var.enable_cloudfront
  enable_waf_logging     = var.enable_waf_logging
  waf_log_retention_days = var.waf_log_retention_days

  # 기존 인증서 ARN을 전달한 경우 새 인증서를 요청하지 않는다.
  domain_name = var.acm_certificate_arn == null ? var.domain_name : ""

  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }
}

# RDS · EFS · S3(로그·X-Ray) · ElastiCache · AmazonMQ · AWS Backup
#
# 데이터 정책은 루트 입력으로 노출한다. 환경별 tfvars에서 용량·보관·정비 창을 조정한다.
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

  rds_instance_class                = var.rds_instance_class
  enable_external_replication       = var.enable_gcp_vpn
  enable_failback_target            = var.prepare_gcp_failback
  rds_engine_version                = var.rds_engine_version
  rds_parameter_group_family        = var.rds_parameter_group_family
  rds_db_name                       = var.rds_db_name
  rds_master_username               = var.rds_master_username
  rds_master_user_secret_kms_key_id = var.rds_master_user_secret_kms_key_id
  efs_performance_mode              = var.efs_performance_mode
  efs_throughput_mode               = var.efs_throughput_mode
  rds_multi_az                      = var.rds_multi_az
  rds_backup_retention_days         = var.rds_backup_retention_days
  rds_deletion_protection           = var.rds_deletion_protection
  redis_node_type                   = var.redis_node_type
  redis_engine_version              = var.redis_engine_version
  redis_replicas                    = var.redis_replicas
  redis_parameter_group_family      = var.redis_parameter_group_family
  redis_maxmemory_policy            = var.redis_maxmemory_policy
  mq_instance_type                  = var.mq_instance_type
  mq_engine_version                 = var.mq_engine_version
  mq_deployment_mode                = var.mq_deployment_mode
  mq_username                       = var.mq_username
  efs_transition_to_ia              = var.efs_transition_to_ia
  backup_retention_days             = var.backup_retention_days
  rds_allocated_storage             = var.rds_allocated_storage
  rds_max_allocated_storage         = var.rds_max_allocated_storage
  rds_backup_window                 = var.rds_backup_window
  rds_maintenance_window            = var.rds_maintenance_window
  rds_log_retention_days            = var.rds_log_retention_days
  rds_slow_query_threshold_seconds  = var.rds_slow_query_threshold_seconds
  logs_ia_transition_days           = var.logs_ia_transition_days
  logs_glacier_transition_days      = var.logs_glacier_transition_days
  logs_expiration_days              = var.logs_expiration_days
  logs_noncurrent_expiration_days   = var.logs_noncurrent_expiration_days
  xray_ia_transition_days           = var.xray_ia_transition_days
  xray_noncurrent_expiration_days   = var.xray_noncurrent_expiration_days
  redis_snapshot_retention_days     = var.redis_snapshot_retention_days
  redis_snapshot_window             = var.redis_snapshot_window
  redis_maintenance_window          = var.redis_maintenance_window
  mq_log_group_name                 = var.mq_log_group_name
  mq_log_retention_days             = var.mq_log_retention_days
  backup_schedule                   = var.backup_schedule
  backup_start_window               = var.backup_start_window
  backup_completion_window          = var.backup_completion_window
  backup_selection_tag_key          = var.backup_selection_tag_key
  backup_selection_tag_value        = var.backup_selection_tag_value
  enable_data_alarms                = var.enable_data_alarms
  # 관측 파이프라인을 켜면 데이터 경보도 같은 SNS 토픽으로 보낸다. 꺼져 있으면 입력 그대로다.
  data_alarm_actions = (
    var.enable_observability_pipeline
    ? distinct(concat(var.data_alarm_actions, [module.observability.alarm_topic_arn]))
    : var.data_alarm_actions
  )

  enable_cloudtrail       = var.enable_observability_pipeline
  enable_redis_slow_log   = var.enable_observability_pipeline
  redis_apply_immediately = var.redis_apply_immediately
}

# Failback 역복제는 RDS가 준비된 뒤 별도 스위치로 만든다. Terraform apply는
# task를 시작하지 않으며, 쓰기 중지와 endpoint 검증 뒤 운영자가 시작한다.
module "gcp_failback_dms" {
  source = "../../modules/35-dms"

  enabled     = var.enable_gcp_failback_dms
  name_prefix = local.name_prefix
  common_tags = local.common_tags

  vpc_id                       = module.network.vpc_id
  subnet_ids                   = module.network.private_data_subnet_ids
  source_cidrs                 = var.gcp_replication_cidrs
  target_rds_security_group_id = module.security.rds_security_group_id
  source_secret_arn            = var.gcp_failback_source_secret_arn
  source_certificate_arn       = var.gcp_failback_source_certificate_arn
  target_secret_arn            = module.data.dms_failback_target_secret_arn
  source_database_name         = var.rds_db_name
  target_database_name         = var.rds_db_name
  replication_instance_class   = var.gcp_failback_dms_instance_class
  allocated_storage            = var.gcp_failback_dms_allocated_storage
  alarm_actions                = var.data_alarm_actions

  depends_on = [module.gcp_vpn]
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

  bastion_ami_id = var.bastion_ami_id

  # 세션 기록을 CloudWatch Logs 로 보낸다. 쓰기 정책은 20-security 의 Bastion 역할에 붙고,
  # Karpenter 노드 역할에는 module.karpenter 가 붙인다.
  enable_session_logging = var.enable_observability_pipeline
  bastion_role_name      = module.security.bastion_role_name

  enable_access_logs = var.enable_access_logs
  logs_bucket_arn    = module.data.logs_bucket_arn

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

  dns_zone_name   = var.dns_zone_name
  dns_record_name = var.dns_record_name
}

# Karpenter 컨트롤러/노드 IAM과 인터럽션 큐.
#
# enable_karpenter=false가 기본이다 - eksctl로 클러스터를 만들기 전에는
# OIDC Provider를 조회할 대상이 없다(모듈 내부에서 count로 게이팅한다).
module "karpenter" {
  source = "../../modules/45-karpenter"

  name_prefix = local.name_prefix
  common_tags = local.common_tags

  cluster_name     = var.eks_cluster_name
  enable_karpenter = var.enable_karpenter

  enable_cloudwatch_observability = var.enable_cloudwatch_observability

  # 세션 기본 설정은 계정 공용이라 노드로 여는 세션도 스트리밍한다. 쓰기 권한이 없으면
  # 기록 없이 열리므로 Bastion 과 같은 플래그로 노드 역할에도 권한을 붙인다.
  enable_session_logging = var.enable_observability_pipeline
  session_log_group_arn  = module.platform.session_log_group_arn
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

  cluster_name      = var.eks_cluster_name
  github_owner      = "HappyGladDelightedJoy"
  gitops_repository = "bitcomputer-gitops"

  enable_cluster_access = var.enable_argocd_cluster_access
}


# IAM 역할은 Terraform, Kubernetes ServiceAccount/워크로드는 GitOps가 소유한다.
module "app" {
  source               = "../../modules/50-app"
  name_prefix          = local.name_prefix
  common_tags          = local.common_tags
  cluster_name         = var.eks_cluster_name
  xray_bucket_arn      = module.data.xray_bucket_arn
  enable_app_s3_access = var.enable_app_s3_access
  workload_s3_access   = var.workload_s3_access
}

# Datadog 으로 가는 AWS 쪽 관측 경로 - Metric Streams·Firehose(서울·us-east-1),
# EMR/Logs 지표 필터·쿼리, 전달 경보, 값이 비어 있는 시크릿, 통합 역할.
#
# EKS 컨트롤 플레인 로그 그룹은 eksctl 이 만들므로 그 그룹에 붙는 필터는 cluster
# 단계(enable_karpenter)와 함께 켠다. us-east-1 자원은 모듈 안에서 region 인자로
# 만든다(40-platform 60-access-logs.tf 와 같다) - provider alias 를 넘기지 않는다.
module "observability" {
  source = "../../modules/60-observability"

  name_prefix        = local.name_prefix
  common_tags        = local.common_tags
  cluster_name       = var.eks_cluster_name
  secret_path_prefix = "${var.project_name}/${var.environment}"

  enable_observability_pipeline = var.enable_observability_pipeline
  enable_cluster_log_filters    = var.enable_observability_pipeline && var.enable_karpenter
  datadog_external_id           = var.datadog_external_id

  # Disabled by default. Original AWS logs are preserved; Lambda emits an allowlist only.
  enable_sanitized_edge_logs           = var.enable_sanitized_edge_logs
  edge_cloudfront_delivery_source_name = module.platform.cloudfront_log_delivery_source_name
  edge_waf_log_group_name              = module.security.waf_log_group_name

  logs_bucket_arn = module.data.logs_bucket_arn

  log_group_names = {
    cloudtrail    = module.data.cloudtrail_log_group_name
    vpc_flow      = module.network.flow_log_group_name
    rds_error     = module.data.rds_log_groups["error"]
    rds_slowquery = module.data.rds_log_groups["slowquery"]
    mq_general    = var.mq_log_group_name == "" ? null : var.mq_log_group_name
    redis_slow    = module.data.redis_slow_log_group_name
  }
}
