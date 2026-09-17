output "bastion_instance_id" {
  description = "Private SSM Bastion EC2 Instance ID"
  value       = aws_instance.bastion.id
}

output "bastion_private_ip" {
  description = "Private SSM Bastion의 Private IPv4 주소"
  value       = aws_instance.bastion.private_ip
}

output "bastion_availability_zone" {
  description = "Private SSM Bastion이 배치된 Availability Zone"
  value       = aws_instance.bastion.availability_zone
}

output "custom_domain_name" {
  description = "CloudFront를 가리키는 DNS 레코드 이름. 레코드를 만들지 않으면 null"
  value       = local.manage_dns ? aws_route53_record.cloudfront[0].name : null
}

output "cloudfront_domain_name" {
  description = "CloudFront 배포 도메인. 비활성 상태에서는 null"
  value       = one(aws_cloudfront_distribution.this[*].domain_name)
}

output "cloudfront_distribution_id" {
  description = "CloudFront 배포 ID. 비활성 상태에서는 null"
  value       = one(aws_cloudfront_distribution.this[*].id)
}

output "cloudfront_vpc_origin_id" {
  description = "ALB용 CloudFront VPC Origin ID. 비활성 상태에서는 null"
  value       = one(aws_cloudfront_vpc_origin.alb[*].id)
}

output "cloudfront_log_delivery_id" {
  description = "CloudFront v2 로그 전달 ID. 비활성 상태에서는 null"
  value       = one(aws_cloudwatch_log_delivery.cloudfront[*].id)
}

output "cloudfront_log_delivery_source_name" {
  description = "Existing CloudFront v2 source for optional additional sanitized destinations."
  value       = one(aws_cloudwatch_log_delivery_source.cloudfront[*].name)
}

output "session_log_group_name" {
  description = "Session Manager 세션 로그 그룹 이름. 비활성 시 null"
  value       = one(aws_cloudwatch_log_group.session[*].name)
}

output "session_log_group_arn" {
  description = "Session Manager 세션 로그 그룹 ARN. 45-karpenter 노드 역할 쓰기 정책에 넘긴다. 비활성 시 null"
  value       = one(aws_cloudwatch_log_group.session[*].arn)
}
