output "bastion_instance_id" {
  description = "Private SSM Bastion EC2 Instance ID"
  value       = aws_instance.bastion.id
}

output "bastion_private_ip" {
  description = "Private SSM Bastion의 Private Ipv4 주소"
  value       = aws_instance.bastion.private_ip
}

output "bastion_availability_zone" {
  description = "Private SSM Bastion이 배치된 Availability Zone"
  value       = aws_instance.bastion.availability_zone
}

output "cloudfront_domain_name" {
  description = "CloudFront 배포 도메인(*.cloudfront.net). enable_cloudfront=false면 null"
  value       = try(one(aws_cloudfront_distribution.this[*].domain_name), null)
}

output "cloudfront_distribution_id" {
  description = "CloudFront 배포 ID. enable_cloudfront=false면 null"
  value       = try(one(aws_cloudfront_distribution.this[*].id), null)
}
output "bastion_tools_bucket" {
  description = "인터넷이 있는 환경에서 도구 번들을 업로드할 S3 버킷."
  value       = aws_s3_bucket.tools.bucket
}

output "bastion_tools_document" {
  description = "SHA-256 검증 후 도구를 설치하는 SSM 문서."
  value       = aws_ssm_document.bastion_tools.name
}

output "cloudfront_log_delivery_id" {
  description = "CloudFront v2 로그 전달 ID. 비활성화 시 null."
  value       = try(aws_cloudwatch_log_delivery.cloudfront[0].id, null)
}
