output "bastion_instance_id" {
  description = "Bastion EC2 인스턴스 ID. SSM 세션 대상으로 쓴다"
  value       = aws_instance.bastion.id
}

output "cloudfront_domain_name" {
  description = "CloudFront 배포 도메인(*.cloudfront.net). enable_cloudfront=false면 null"
  value       = try(one(aws_cloudfront_distribution.this[*].domain_name), null)
}

output "cloudfront_distribution_id" {
  description = "CloudFront 배포 ID. enable_cloudfront=false면 null"
  value       = try(one(aws_cloudfront_distribution.this[*].id), null)
}
