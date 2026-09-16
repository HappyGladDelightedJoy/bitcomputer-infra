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
  description = "CloudFront용 WAF Web ACL ARN. 비활성 상태에서는 null"
  value       = one(aws_wafv2_web_acl.cloudfront[*].arn)
}

output "acm_certificate_arn" {
  description = "이 모듈에서 요청한 인증서 ARN. 미생성 시 null이며 발급 완료를 의미하지 않는다."
  value       = one(aws_acm_certificate.cloudfront[*].arn)
}

output "acm_validation_records" {
  description = "도메인의 DNS에 등록해야 하는 인증서 검증 레코드"
  value = flatten([
    for certificate in aws_acm_certificate.cloudfront : [
      for option in certificate.domain_validation_options : {
        domain_name = option.domain_name
        name        = option.resource_record_name
        type        = option.resource_record_type
        value       = option.resource_record_value
      }
    ]
  ])
}

output "waf_log_group_name" {
  description = "WAF 로그를 보내는 us-east-1 CloudWatch 로그 그룹 이름. 비활성 시 null"
  value       = one(aws_cloudwatch_log_group.waf[*].name)
}

output "bastion_role_name" {
  description = "Private SSM Bastion IAM Role 이름. 40-platform이 세션 로그 쓰기 정책을 붙인다."
  value       = aws_iam_role.bastion.name
}
