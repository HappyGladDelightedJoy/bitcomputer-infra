output "rds_security_group_id" {
  description = "RDS MySQL에 연결할 Security Group ID"
  value       = aws_security_group.data["rds"].id
}

output "elasticache_security_group_id" {
  description = "ElastiCache Redis에 연결할 Security Group ID"
  value       = aws_security_group.data["elasticache"].id
}

output "amazonmq_security_group_id" {
  description = "AmazonMQ RabbitMQ에 연결할 Security Group ID"
  value       = aws_security_group.data["amazonmq"].id
}

output "efs_security_group_id" {
  description = "EFS Mount Target에 연결할 Security Group ID"
  value       = aws_security_group.data["efs"].id
}

output "bastion_security_group_id" {
  description = "Private SSM Bastion에 연결할 Security Group ID"
  value       = aws_security_group.bastion.id
}

output "bastion_role_arn" {
  description = "Private SSM Bastion IAM Role ARN"
  value       = aws_iam_role.bastion.arn
}

output "bastion_instance_profile_name" {
  description = "Private SSM Bastion에 연결할 IAM Instance Profile 이름"
  value       = aws_iam_instance_profile.bastion.name
}

output "rds_kms_key_id" {
  description = "RDS 전용 KMS Key ID"
  value       = aws_kms_key.rds.key_id
}

output "rds_kms_key_arn" {
  description = "RDS 전용 KMS Key ARN"
  value       = aws_kms_key.rds.arn
}

output "rds_kms_alias_name" {
  description = "RDS 전용 KMS Alias 이름"
  value       = aws_kms_alias.rds.name
}

output "waf_web_acl_arn" {
  description = "CloudFront에 붙일 WebACL ARN (scope CLOUDFRONT)"
  value       = aws_wafv2_web_acl.cloudfront.arn
}

output "acm_certificate_arn" {
  description = "CloudFront용 ACM 인증서 ARN. domain_name이 비어 있으면 null"
  value       = var.domain_name != "" ? aws_acm_certificate.cloudfront[0].arn : null
}

output "acm_validation_records" {
  description = "ACM DNS 검증에 등록해야 할 CNAME 레코드 목록. domain_name이 비어 있으면 빈 목록"
  value = var.domain_name != "" ? [
    for option in aws_acm_certificate.cloudfront[0].domain_validation_options : {
      name  = option.resource_record_name
      type  = option.resource_record_type
      value = option.resource_record_value
    }
  ] : []
}
output "waf_log_group_name" {
  description = "us-east-1 WAF 로그 그룹. 비활성화 시 null."
  value       = try(aws_cloudwatch_log_group.waf[0].name, null)
}
