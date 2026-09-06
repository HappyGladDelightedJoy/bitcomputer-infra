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
