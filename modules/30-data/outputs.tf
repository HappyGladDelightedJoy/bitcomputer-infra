output "rds_address" {
  description = "RDS 엔드포인트 호스트명"
  value       = aws_db_instance.main.address
}

output "rds_port" {
  description = "RDS 포트"
  value       = aws_db_instance.main.port
}

output "rds_master_user_secret_arn" {
  description = "manage_master_user_password가 만든 Secrets Manager 시크릿 ARN"
  value       = aws_db_instance.main.master_user_secret[0].secret_arn
}

output "redis_primary_endpoint" {
  description = "ElastiCache Redis Primary 엔드포인트 호스트명"
  value       = aws_elasticache_replication_group.main.primary_endpoint_address
}

output "redis_port" {
  description = "ElastiCache Redis 포트"
  value       = 6379
}

output "mq_amqps_endpoint" {
  description = "AmazonMQ 브로커 호스트명 (포트 5671은 별도 상수)"
  value       = local.mq_host
}

output "mq_secret_arn" {
  description = "AmazonMQ username/password/host를 담은 Secrets Manager 시크릿 ARN"
  value       = aws_secretsmanager_secret.mq.arn
}

output "efs_id" {
  description = "EFS 파일 시스템 ID"
  value       = aws_efs_file_system.main.id
}

output "xray_bucket" {
  description = "X-ray 산출물 S3 버킷 이름"
  value       = aws_s3_bucket.xray.bucket
}

output "logs_bucket" {
  description = "로그 수집용 S3 버킷 이름"
  value       = aws_s3_bucket.logs.bucket
}

output "backup_vault_name" {
  description = "AWS Backup Vault 이름"
  value       = aws_backup_vault.main.name
}
