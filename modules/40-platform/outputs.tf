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

output "bastion_tools_bucket" {
  description = "인터넷이 있는 환경에서 도구 번들을 업로드할 S3 버킷"
  value       = aws_s3_bucket.tools.bucket
}

output "bastion_tools_document" {
  description = "SHA-256 검증 후 도구를 설치하는 SSM 문서 이름"
  value       = aws_ssm_document.bastion_tools.name
}

output "cloudfront_log_delivery_id" {
  description = "CloudFront v2 로그 전달 ID. 비활성 상태에서는 null"
  value       = one(aws_cloudwatch_log_delivery.cloudfront[*].id)
}
