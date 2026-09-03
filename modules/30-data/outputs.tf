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
