# Network
output "vpc_id" {
  value = module.network.vpc_id
}

output "private_app_subnet_ids" {
  value = module.network.private_app_subnet_ids
}

output "private_data_subnet_ids" {
  value = module.network.private_data_subnet_ids
}

# Bastion
output "bastion_instance_id" {
  value = module.platform.bastion_instance_id
}

output "bastion_private_ip" {
  value = module.platform.bastion_private_ip
}

output "bastion_role_arn" {
  value = module.security.bastion_role_arn
}

# Data
output "rds_address" {
  value = module.data.rds_address
}

output "rds_port" {
  value = module.data.rds_port
}

output "rds_db_name" {
  value = module.data.rds_db_name
}

output "rds_master_user_secret_arn" {
  value = module.data.rds_master_user_secret_arn
}

output "rds_kms_key_arn" {
  value = module.security.rds_kms_key_arn
}

output "efs_id" {
  value = module.data.efs_id
}

output "s3_logs_bucket_id" {
  value = module.data.s3_logs_bucket_id
}

output "s3_xray_bucket_id" {
  value = module.data.s3_xray_bucket_id
}

output "redis_primary_endpoint" {
  value = module.data.redis_primary_endpoint
}

output "redis_port" {
  value = module.data.redis_port
}

output "mq_amqp_endpoints" {
  value = module.data.mq_amqp_endpoints
}

output "mq_master_secret_arn" {
  value = module.data.mq_master_secret_arn
}

output "backup_vault_name" {
  value = module.data.backup_vault_name
}

output "backup_selection_tag" {
  value = module.data.backup_selection_tag
}

# Karpenter
output "karpenter_controller_role_arn" {
  value = module.karpenter.controller_role_arn
}

output "karpenter_node_role_arn" {
  value = module.karpenter.node_role_arn
}

output "karpenter_node_instance_profile_name" {
  value = module.karpenter.node_instance_profile_name
}

output "karpenter_interruption_queue_name" {
  value = module.karpenter.interruption_queue_name
}

# Managed Argo CD
output "argocd_capability_role_arn" {
  value = module.argocd.capability_role_arn
}

output "argocd_codeconnections_connection_arn" {
  value = module.argocd.codeconnections_connection_arn
}

output "argocd_codeconnections_connection_status" {
  value = module.argocd.codeconnections_connection_status
}

output "argocd_gitops_repo_url" {
  value = module.argocd.gitops_repo_url
}

output "argocd_cluster_arn" {
  value = module.argocd.cluster_arn
}

# CloudFront / WAF
output "cloudfront_domain_name" {
  value = module.platform.cloudfront_domain_name
}

output "cloudfront_distribution_id" {
  value = module.platform.cloudfront_distribution_id
}

output "cloudfront_vpc_origin_id" {
  value = module.platform.cloudfront_vpc_origin_id
}

output "waf_web_acl_arn" {
  value = module.security.waf_web_acl_arn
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
