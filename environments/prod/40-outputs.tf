# bitcomputer-gitops의 envs/prod/values.yaml에 옮겨 적는 값 전부.
#
# `terraform -chdir=environments/prod output -json`로 한 번에 뽑아
# gitops 쪽 values를 채운다. 값이 비밀이면(예: Secrets Manager ARN) 여기
# 출력은 ARN까지만이고, 실제 비밀은 External Secrets Operator가 런타임에
# Secrets Manager에서 직접 읽는다.

output "vpc_id" {
  description = "VPC ID"
  value       = module.network.vpc_id
}

output "private_app_subnet_ids" {
  description = "AZ 순서에 대응하는 Private App Subnet ID 목록"
  value       = module.network.private_app_subnet_ids
}

output "rds_address" {
  description = "RDS MySQL 엔드포인트 주소"
  value       = module.data.rds_address
}

output "rds_master_user_secret_arn" {
  description = "RDS가 관리하는 마스터 사용자 비밀번호 Secrets Manager ARN"
  value       = module.data.rds_master_user_secret_arn
}

output "redis_primary_endpoint" {
  description = "ElastiCache Redis Primary 엔드포인트"
  value       = module.data.redis_primary_endpoint
}

output "mq_amqps_endpoint" {
  description = "AmazonMQ RabbitMQ AMQPS 엔드포인트 호스트 (포트 5671은 별도)"
  value       = module.data.mq_amqps_endpoint
}

output "mq_secret_arn" {
  description = "AmazonMQ 사용자명·비밀번호·호스트를 담은 Secrets Manager ARN"
  value       = module.data.mq_secret_arn
}

output "efs_id" {
  description = "EFS 파일시스템 ID (images-storage·xray-storage PVC가 참조)"
  value       = module.data.efs_id
}

output "xray_bucket" {
  description = "X-Ray 코퍼스·모델 S3 버킷 이름"
  value       = module.data.xray_bucket
}

output "logs_bucket" {
  description = "애플리케이션 로그 S3 버킷 이름"
  value       = module.data.logs_bucket
}

output "karpenter_controller_role_arn" {
  description = "Karpenter 컨트롤러 IRSA 역할 ARN. enable_karpenter=false면 null"
  value       = module.karpenter.controller_role_arn
}

output "karpenter_node_instance_profile_name" {
  description = "EC2NodeClass.spec.instanceProfile에 넣을 인스턴스 프로파일 이름. enable_karpenter=false면 null"
  value       = module.karpenter.node_instance_profile_name
}

output "karpenter_interruption_queue_name" {
  description = "Karpenter settings.interruptionQueue에 넣을 SQS 큐 이름. enable_karpenter=false면 null"
  value       = module.karpenter.interruption_queue_name
}

output "bastion_instance_id" {
  description = "Bastion EC2 인스턴스 ID. SSM 세션 대상"
  value       = module.platform.bastion_instance_id
}

output "cloudfront_domain_name" {
  description = "CloudFront 배포 도메인. enable_cloudfront=false면 null"
  value       = module.platform.cloudfront_domain_name
}

output "argocd_capability_role_arn" {
  description = "eksctl/argocd-capability.yaml 의 roleArn"
  value       = module.argocd.capability_role_arn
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
