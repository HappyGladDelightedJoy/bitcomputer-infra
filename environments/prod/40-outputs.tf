# bitcomputer-gitops의 envs/prod/values.yaml에 옮겨 적는 값 전부.
#
# `terraform -chdir=environments/prod output -json`로 한 번에 뽑아
# gitops 쪽 values를 채운다. 값이 비밀이면(예: Secrets Manager ARN) 여기
# 출력은 ARN까지만이고, 실제 비밀은 External Secrets Operator가 런타임에
# Secrets Manager에서 직접 읽는다.
#
# 출력 이름은 gitops 계약을 기준으로 한다.

# Network
output "vpc_id" {
  description = "VPC ID"
  value       = module.network.vpc_id
}

output "private_app_subnet_ids" {
  description = "AZ 순서에 대응하는 Private App Subnet ID 목록"
  value       = module.network.private_app_subnet_ids
}

output "private_data_subnet_ids" {
  description = "AZ 순서에 대응하는 Private Data Subnet ID 목록"
  value       = module.network.private_data_subnet_ids
}

# Bastion
output "bastion_instance_id" {
  description = "Bastion EC2 인스턴스 ID. SSM 세션 대상"
  value       = module.platform.bastion_instance_id
}

output "bastion_private_ip" {
  description = "Bastion의 Private IPv4 주소"
  value       = module.platform.bastion_private_ip
}

output "bastion_role_arn" {
  description = "Bastion IAM Role ARN"
  value       = module.security.bastion_role_arn
}

# Data
output "rds_address" {
  description = "RDS MySQL 엔드포인트 주소"
  value       = module.data.rds_address
}

output "rds_port" {
  description = "RDS MySQL 포트"
  value       = module.data.rds_port
}

output "rds_db_name" {
  description = "초기 데이터베이스 이름"
  value       = module.data.rds_db_name
}

output "rds_master_user_secret_arn" {
  description = "RDS가 관리하는 마스터 사용자 비밀번호 Secrets Manager ARN"
  value       = module.data.rds_master_user_secret_arn
}

output "rds_kms_key_arn" {
  description = "RDS 저장 데이터 암호화에 사용하는 고객 관리형 KMS Key ARN"
  value       = module.security.rds_kms_key_arn
}

output "redis_primary_endpoint" {
  description = "ElastiCache Redis Primary 엔드포인트"
  value       = module.data.redis_primary_endpoint
}

output "redis_port" {
  description = "ElastiCache Redis 포트"
  value       = module.data.redis_port
}

output "mq_amqps_endpoint" {
  description = "AmazonMQ RabbitMQ AMQPS 엔드포인트 호스트 (포트 5671은 별도)"
  value       = module.data.mq_amqps_endpoint
}

output "mq_secret_arn" {
  description = "AmazonMQ 사용자명·비밀번호·호스트를 담은 Secrets Manager ARN"
  value       = module.data.mq_secret_arn
}

output "mq_general_log_group" {
  description = "배포 스크립트가 import 대상을 정할 때 읽는 로그 그룹"
  value       = module.data.mq_general_log_group
}

output "efs_id" {
  description = "EFS 파일시스템 ID (images-storage·xray-storage PVC가 참조)"
  value       = module.data.efs_id
}

output "efs_failback_access_points" {
  description = "GitOps 정적 PV가 사용할 images/certificates EFS access point ID"
  value       = module.data.efs_failback_access_points
}

output "xray_bucket" {
  description = "X-Ray 코퍼스·모델 S3 버킷 이름"
  value       = module.data.xray_bucket
}

output "logs_bucket" {
  description = "CloudFront v2·ALB 로그 목적지 버킷. 컨테이너 로그 수집기는 별도 구성."
  value       = module.data.logs_bucket
}

output "data_topology" {
  description = "환경에 실제 연결한 데이터 자원 구성"
  value       = module.data.topology
}

# Backup
output "backup_vault_name" {
  description = "백업 작업 조회/복원용 Vault"
  value       = module.data.backup_vault_name
}

output "backup_selection_tag" {
  description = "GitOps EBS StorageClass가 붙여야 하는 백업 태그"
  value       = module.data.backup_selection_tag
}

output "restore_role_arn" {
  description = "AWS Backup 복원 시 전달할 역할 ARN"
  value       = module.data.restore_role_arn
}

# Karpenter
output "karpenter_controller_role_arn" {
  description = "Karpenter 컨트롤러 IRSA 역할 ARN. enable_karpenter=false면 null"
  value       = module.karpenter.controller_role_arn
}

output "karpenter_node_role_arn" {
  description = "Karpenter 노드 IAM Role ARN. enable_karpenter=false면 null"
  value       = module.karpenter.node_role_arn
}

output "karpenter_node_instance_profile_name" {
  description = "EC2NodeClass.spec.instanceProfile에 넣을 인스턴스 프로파일 이름. enable_karpenter=false면 null"
  value       = module.karpenter.node_instance_profile_name
}

output "karpenter_interruption_queue_name" {
  description = "Karpenter settings.interruptionQueue에 넣을 SQS 큐 이름. enable_karpenter=false면 null"
  value       = module.karpenter.interruption_queue_name
}

# Managed Argo CD
output "argocd_capability_role_arn" {
  description = "eksctl/argocd-capability.yaml 의 roleArn"
  value       = module.argocd.capability_role_arn
}

output "argocd_codeconnections_connection_arn" {
  description = "Argo CD가 사용하는 CodeConnections Connection ARN"
  value       = module.argocd.codeconnections_connection_arn
}

output "argocd_connection_arn" {
  description = "배포 전 승인 상태 확인에 쓰는 CodeConnections ARN. argocd_codeconnections_connection_arn과 같은 값"
  value       = module.argocd.codeconnections_connection_arn
}

output "argocd_codeconnections_status" {
  description = "PENDING 이면 콘솔에서 GitHub 승인이 아직이다. AVAILABLE 이어야 Argo CD 가 레포를 읽는다"
  value       = module.argocd.codeconnections_connection_status
}

output "argocd_gitops_repo_url" {
  description = "gitops argocd/*.yaml 의 git repoURL (CodeConnections 형식)"
  value       = module.argocd.gitops_repo_url
}

output "argocd_cluster_arn" {
  description = "gitops bootstrap/cluster-in-cluster.yaml · appproject-default.yaml 의 server"
  value       = module.argocd.cluster_arn
}

# App IRSA
output "s3_service_accounts" {
  description = "GitOps ServiceAccount에 연결할 IRSA ARN과 이름"
  value       = module.app.s3_service_accounts
}

# CloudFront / WAF / ACM
output "custom_domain_name" {
  description = "CloudFront를 가리키는 DNS 레코드 이름. 레코드를 만들지 않으면 null"
  value       = module.platform.custom_domain_name
}

output "cloudfront_domain_name" {
  description = "CloudFront 배포 도메인. enable_cloudfront=false면 null"
  value       = module.platform.cloudfront_domain_name
}

output "cloudfront_distribution_id" {
  description = "CloudFront 배포 ID. enable_cloudfront=false면 null"
  value       = module.platform.cloudfront_distribution_id
}

output "efs_failback" {
  description = "GCP→AWS 파일 반환에 필요한 EFS 사설 IP와 고정 access point."
  value = {
    mount_target_ips = module.data.efs_mount_target_ips
    access_points    = module.data.efs_failback_access_points
  }
}

output "gcp_failback_dms" {
  description = "수동 start/stop/검증에 사용할 GCP→AWS DMS 리소스 ARN."
  value = {
    task_arn             = module.gcp_failback_dms.replication_task_arn
    replication_instance = module.gcp_failback_dms.replication_instance_arn
    source_endpoint_arn  = module.gcp_failback_dms.source_endpoint_arn
    target_endpoint_arn  = module.gcp_failback_dms.target_endpoint_arn
    security_group_id    = module.gcp_failback_dms.security_group_id
    target_secret_arn    = module.data.dms_failback_target_secret_arn
  }
}

output "cloudfront_vpc_origin_id" {
  description = "ALB용 CloudFront VPC Origin ID. enable_cloudfront=false면 null"
  value       = module.platform.cloudfront_vpc_origin_id
}

output "cloudfront_log_delivery_id" {
  description = "CloudFront v2 로그 전달 ID. enable_access_logs=false면 null"
  value       = module.platform.cloudfront_log_delivery_id
}

output "alb_access_log_attributes" {
  description = "GitOps LBC LoadBalancerConfiguration에 전달할 ALB 속성. 이 output만으로 ALB 설정은 바뀌지 않는다."
  value = {
    "access_logs.s3.enabled" = "true"
    "access_logs.s3.bucket"  = module.data.logs_bucket
    "access_logs.s3.prefix"  = "alb"
  }
}

output "waf_web_acl_arn" {
  description = "CloudFront에 연결한 WAF Web ACL ARN. 비활성 상태에서는 null"
  value       = module.security.waf_web_acl_arn
}

output "waf_log_group_name" {
  description = "WAF 요청 로그(us-east-1 CloudWatch) 그룹 이름. 비활성 상태에서는 null"
  value       = module.security.waf_log_group_name
}

output "acm_certificate_arn" {
  description = "CloudFront에 전달할 인증서 ARN. 발급 상태는 별도 확인한다."
  value = (
    var.acm_certificate_arn != null
    ? var.acm_certificate_arn
    : module.security.acm_certificate_arn
  )
}

output "acm_validation_records" {
  description = "Terraform으로 요청한 인증서의 DNS 검증 레코드"
  value       = module.security.acm_validation_records
}

# Observability. 비활성 상태에서는 전부 null 이라 plan 에 출력 변경이 생기지 않는다.
output "datadog_integration_role_arn" {
  description = "Datadog AWS 통합(AP1)에 등록할 역할 ARN. External ID 가 없거나 비활성 시 null"
  value       = module.observability.datadog_integration_role_arn
}

output "observability_alarm_topic_arn" {
  description = "서울 관측 경보 SNS 토픽 ARN. 구독은 손으로 만든다. 비활성 시 null"
  value       = module.observability.alarm_topic_arn
}

output "datadog_secret_name" {
  description = "gateway ExternalSecret 이 읽는 Datadog API 키 시크릿 이름. 비활성 시 null"
  value       = module.observability.datadog_secret_name
}

output "observability_db_secret_name" {
  description = "sql_query 수신기 ExternalSecret 이 읽는 DB 읽기 계정 시크릿 이름. 비활성 시 null"
  value       = module.observability.observability_db_secret_name
}

output "datadog_firehose_secret_arns" {
  description = "Firehose API 키 시크릿 ARN(primary·us_east_1). 값을 손으로 넣는다. 비활성 시 null"
  value       = module.observability.firehose_secret_arns
}

# 배포 파이프라인 계약
output "deployment_contract" {
  description = "Nonsecret deployment identity and cumulative phase flags for CI and handoff."
  value = {
    environment                     = var.environment
    project_name                    = var.project_name
    region                          = var.region
    cluster_name                    = var.eks_cluster_name
    enable_karpenter                = var.enable_karpenter
    enable_bastion_cluster_access   = var.enable_bastion_cluster_access
    enable_argocd_cluster_access    = var.enable_argocd_cluster_access
    enable_cloudfront               = var.enable_cloudfront
    enable_cloudwatch_observability = var.enable_cloudwatch_observability
    alb_arn                         = var.alb_arn
    mq_log_group_name               = var.mq_log_group_name
  }
}
