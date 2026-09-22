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

output "dms_failback_target_secret_arn" {
  description = "serverName 형식으로 수동 채울 DMS 전용 RDS target secret ARN."
  value       = try(aws_secretsmanager_secret.dms_failback_target[0].arn, null)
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

output "backup_vault_name" {
  description = "AWS Backup Vault 이름"
  value       = aws_backup_vault.main.name
}

output "rds_identifier" {
  description = "RDS 식별자."
  value       = aws_db_instance.main.identifier
}

output "rds_arn" {
  description = "RDS ARN."
  value       = aws_db_instance.main.arn
}

output "efs_arn" {
  description = "EFS ARN."
  value       = aws_efs_file_system.main.arn
}

output "redis_reader_endpoint" {
  description = "Redis 읽기 endpoint."
  value       = aws_elasticache_replication_group.main.reader_endpoint_address
}

output "mq_broker_id" {
  description = "Amazon MQ 브로커 ID."
  value       = aws_mq_broker.main.id
}

output "mq_broker_arn" {
  description = "Amazon MQ 브로커 ARN."
  value       = aws_mq_broker.main.arn
}

output "mq_general_log_group" {
  description = "배포 스크립트가 import 대상을 정할 때 읽는 그룹 이름."
  value       = "/aws/amazonmq/broker/${aws_mq_broker.main.id}/general"
}

output "mq_console_urls" {
  description = "브로커 관리 콘솔 URL. private 접근 경로 필요."
  value       = aws_mq_broker.main.instances[*].console_url
}

output "xray_bucket_arn" {
  description = "S3 IAM 정책용 X-ray 버킷 ARN."
  value       = aws_s3_bucket.xray.arn
}

output "logs_bucket_arn" {
  description = "로그 목적지 ARN. 로그 전달 정책 생성 후 사용."
  value       = aws_s3_bucket.logs.arn
  depends_on  = [aws_s3_bucket_policy.logs]
}

output "backup_vault_arn" {
  description = "Backup Vault ARN."
  value       = aws_backup_vault.main.arn
}

output "backup_plan_id" {
  description = "Backup Plan ID."
  value       = aws_backup_plan.main.id
}

output "backup_role_arn" {
  description = "정기 백업 역할 ARN."
  value       = aws_iam_role.backup.arn
}

output "restore_role_arn" {
  description = "복원 작업에 전달할 역할 ARN."
  value       = aws_iam_role.restore.arn
}

output "backup_selection_tag" {
  description = "GitOps StorageClass에 사용할 EBS 백업 태그."
  value       = { key = var.backup_selection_tag_key, value = var.backup_selection_tag_value }
}

output "rds_log_groups" {
  description = "RDS 로그 그룹 이름."
  value       = { for kind, group in aws_cloudwatch_log_group.rds : kind => group.name }
}


output "topology" {
  description = "실제 리소스 설정으로 계산한 데이터 서비스 구성."
  value = {
    rds_multi_az       = aws_db_instance.main.multi_az
    rds_instance_class = aws_db_instance.main.instance_class
    redis_nodes        = aws_elasticache_replication_group.main.num_cache_clusters
    mq_deployment_mode = aws_mq_broker.main.deployment_mode
    mq_subnet_count    = length(aws_mq_broker.main.subnet_ids)
  }
}

# Compatible interfaces from concurrent main data integration.

output "rds_endpoint" {
  description = "RDS host:port endpoint."
  value       = aws_db_instance.main.endpoint
}

output "rds_db_name" {
  description = "Initial database name."
  value       = aws_db_instance.main.db_name
}

output "rds_kms_key_arn" {
  description = "RDS storage CMK ARN; password-secret encryption is configured separately."
  value       = var.rds_kms_key_arn
}

output "efs_dns_name" {
  description = "EFS DNS name for private VPC mounts."
  value       = aws_efs_file_system.main.dns_name
}

output "efs_mount_target_ips" {
  description = "VPN 건너편 파일 복사 호스트가 사용할 EFS mount target 사설 IP."
  value       = [for target in aws_efs_mount_target.main : target.ip_address]
}

output "efs_failback_access_points" {
  description = "GitOps 정적 PV와 일치하는 images/certificates access point ID."
  value       = { for name, point in aws_efs_access_point.failback : name => point.id }
}

output "s3_logs_bucket_id" {
  description = "Compatibility alias for the logs bucket name."
  value       = aws_s3_bucket.logs.bucket
}

output "s3_logs_bucket_arn" {
  description = "Logs bucket ARN, ready after delivery policy creation."
  value       = aws_s3_bucket.logs.arn
  depends_on  = [aws_s3_bucket_policy.logs]
}

output "s3_logs_bucket_domain_name" {
  description = "Logs bucket domain name."
  value       = aws_s3_bucket.logs.bucket_domain_name
}

output "s3_xray_bucket_id" {
  description = "Compatibility alias for the X-ray bucket name."
  value       = aws_s3_bucket.xray.bucket
}

output "s3_xray_bucket_arn" {
  description = "Compatibility alias for the X-ray bucket ARN."
  value       = aws_s3_bucket.xray.arn
}

output "redis_replication_group_id" {
  description = "Redis replication group ID."
  value       = aws_elasticache_replication_group.main.id
}

output "mq_amqp_endpoints" {
  description = "Per-instance AMQPS endpoint lists; preserves the main nested-list interface."
  value       = aws_mq_broker.main.instances[*].endpoints
}

output "mq_master_secret_arn" {
  description = "Compatibility alias for the MQ credentials secret ARN."
  value       = aws_secretsmanager_secret.mq.arn
}

output "backup_plan_arn" {
  description = "AWS Backup plan ARN."
  value       = aws_backup_plan.main.arn
}

output "cloudtrail_log_group_name" {
  description = "관리 이벤트 trail의 CloudWatch 로그 그룹 이름. 비활성 시 null."
  value       = one(aws_cloudwatch_log_group.cloudtrail[*].name)
}

output "redis_slow_log_group_name" {
  description = "Redis slow-log CloudWatch 로그 그룹 이름. 비활성 시 null."
  value       = one(aws_cloudwatch_log_group.redis_slow[*].name)
}

# 루트가 관측 토픽을 더한 결과를 테스트가 확인할 수 있게 드러낸다. 출력이라 plan 변경은 없다.
output "data_alarm_actions" {
  description = "RDS 경보 alarm_actions·ok_actions 에 들어가는 SNS ARN 목록."
  value       = var.data_alarm_actions
}
