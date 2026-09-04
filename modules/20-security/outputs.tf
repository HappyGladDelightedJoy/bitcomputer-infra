output "data_sg_id" {
  description = "RDS·ElastiCache·AmazonMQ·EFS가 공유하는 Security Group ID"
  value       = aws_security_group.data.id
}

output "bastion_sg_id" {
  description = "Bastion EC2에 붙일 Security Group ID"
  value       = aws_security_group.bastion.id
}

output "bastion_role_arn" {
  description = "Bastion IAM 역할 ARN. 40-platform 이 EKS access entry 를 붙이는 데 쓴다"
  value       = aws_iam_role.bastion.arn
}

output "bastion_instance_profile_name" {
  description = "Bastion EC2에 연결할 Instance Profile 이름"
  value       = aws_iam_instance_profile.bastion.name
}

output "rds_kms_key_arn" {
  description = "RDS 스토리지 암호화에 쓰는 고객 관리형 KMS 키 ARN"
  value       = aws_kms_key.rds.arn
}

output "waf_web_acl_arn" {
  description = "CloudFront에 붙일 WebACL ARN (scope CLOUDFRONT)"
  value       = aws_wafv2_web_acl.cloudfront.arn
}

# domain_name이 비어 있으면 인증서를 만들지 않으므로 null을 반환한다.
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
