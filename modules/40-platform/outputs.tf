output "bastion_instance_id" {
  description = "Private SSM Bastion EC2 Instance ID"
  value       = aws_instance.bastion.id
}

output "bastion_private_ip" {
  description = "Private SSM Bastion의 Private Ipv4 주소"
  value       = aws_instance.bastion.id
}

output "bastion_availability_zone" {
  description = "Private SSM Bastion이 배치된 Availability Zone"
  value       = aws_instance.bastion.availability_zone
}
