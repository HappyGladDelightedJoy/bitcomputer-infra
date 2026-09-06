
# 애플리케이션 접속 대상. address 는 host 만, endpoint 는 host:port.
# External Secrets Operator 로 시크릿을 받더라도 host 는 별도로 앱
# 설정에 주입되어야 한다 (시크릿 안에는 host 가 없음).
output "rds_endpoint" {
  description = "RDS 엔드포인트 (host:port)"
  value       = aws_db_instance.main.endpoint
}

output "rds_address" {
  description = "RDS 호스트명 (포트 제외)"
  value       = aws_db_instance.main.address
}

output "rds_port" {
  description = "RDS 포트"
  value       = aws_db_instance.main.port
}

output "rds_db_name" {
  description = "초기 데이터베이스 이름 (적재 스크립트 참조 대상)"
  value       = aws_db_instance.main.db_name
}

output "rds_master_user_secret_arn" {
  description = "AWS 가 관리하는 마스터 사용자 시크릿 ARN (ESO 참조 대상)"
  value       = aws_db_instance.main.master_user_secret[0].secret_arn
}

output "rds_kms_key_arn" {
  description = "RDS 및 마스터 시크릿 암호화용 KMS 키 ARN"
  value       = var.rds_kms_key_arn
}

# ═══════════════════════════════════════════════════════════════════

output "efs_id" {
  description = "EFS 파일 시스템 ID"
  value       = aws_efs_file_system.main.id
}

output "efs_arn" {
  description = "EFS ARN"
  value       = aws_efs_file_system.main.arn
}

output "efs_dns_name" {
  description = "EFS 마운트용 DNS. VPC 내부 확인 필요"
  value       = aws_efs_file_system.main.dns_name
}

# mount target id 는 AZ 별로 1개씩 생성되므로, subnet_id -> mount_target_id 맵으로 출력
/*
output "efs_mount_target_ids" {
  description = "AZ 별 MT id 맵 (subnet_id -> mount_target_id)"
  value       = { for k, mt in aws_efs_mount_target.images : k => mt.id }
}

# access point 추가할 경우 생기는 output
output "efs_access_point_id" {
  description = "PVC volumeAttributes.accessPointId 로 사용"
  value       = aws_efs_access_point.images.id
}

output "efs_access_point_arn" {
  description = "EFS Access Point ARN"
  value       = aws_efs_access_point.images.arn
}
*/

#============================================================

output "s3_logs_bucket_id" {
  description = "로그 버킷 이름"
  value       = aws_s3_bucket.logs.id
}

output "s3_logs_bucket_arn" {
  description = "각 서비스(CloudFront / ALB / WAF) delivery destination 지정 및 bucket policy 작성 시 사용"
  value       = aws_s3_bucket.logs.arn
}

output "s3_logs_bucket_domain_name" {
  description = "CloudFront 로그 destination 지정 시 사용"
  value       = aws_s3_bucket.logs.bucket_domain_name
}

output "s3_xray_bucket_id" {
  description = "xray 산출물 버킷 이름"
  value       = aws_s3_bucket.xray.id
}

output "s3_xray_bucket_arn" {
  description = "앱 IRSA IAM 정책 대상 리소스로 사용"
  value       = aws_s3_bucket.xray.arn
}

#============================================================

output "redis_primary_endpoint" {
  description = "Redis primary endpoint. 앱의 쓰기 커넥션"
  value       = aws_elasticache_replication_group.main.primary_endpoint_address
}

output "redis_reader_endpoint" {
  description = "Redis reader endpoint. 읽기 부하 분산"
  value       = aws_elasticache_replication_group.main.reader_endpoint_address
}

output "redis_port" {
  value = aws_elasticache_replication_group.main.port
}

output "redis_replication_group_id" {
  value = aws_elasticache_replication_group.main.id
}

#============================================================

output "mq_broker_id" {
  value = aws_mq_broker.main.id
}

output "mq_broker_arn" {
  value = aws_mq_broker.main.arn
}

output "mq_amqp_endpoints" {
  description = "AMQPS 접속 엔드포인트 목록"
  value = distinct([
    for endpoint in flatten(aws_mq_broker.main.instances[*].endpoints) :
    endpoint if startswith(endpoint, "amqps://")
  ])
}

output "mq_console_urls" {
  description = "RabbitMQ 관리자 콘솔 URL 목록"
  value       = aws_mq_broker.main.instances[*].console_url
}

output "mq_master_secret_arn" {
  description = "master 계정 secret ARN. K8s 쪽에서 ESO 로 동기화할 대상"
  value       = aws_secretsmanager_secret.mq.arn
}

#============================================================

output "backup_vault_name" {
  description = "Backup vault 이름 (검증 CLI 및 콘솔 조회에 사용)"
  value       = aws_backup_vault.main.name
}

output "backup_vault_arn" {
  description = "Backup vault ARN"
  value       = aws_backup_vault.main.arn
}

output "backup_plan_id" {
  description = "Backup plan ID"
  value       = aws_backup_plan.main.id
}

output "backup_plan_arn" {
  description = "Backup plan ARN"
  value       = aws_backup_plan.main.arn
}

output "backup_selection_tag" {
  description = "백업 대상으로 지정된 태그 (StorageClass tagSpecification 과 일치해야 함)"
  value = {
    key   = var.backup_selection_tag_key
    value = var.backup_selection_tag_value
  }
}

output "backup_role_arn" {
  description = "AWS Backup 서비스가 assume 하는 IAM role ARN"
  value       = aws_iam_role.backup.arn
}