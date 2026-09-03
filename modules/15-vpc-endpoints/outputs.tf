output "security_group_id" {
  description = "Interface VPC Endpoint에 연결한 Security Group ID"
  value       = aws_security_group.vpc_endpoints.id
}

output "s3_vpc_endpoint_id" {
  description = "Private App/Data Route Table에 연결한 S3 Gateway Endpoint ID"
  value       = aws_vpc_endpoint.s3.id
}

output "interface_vpc_endpoint_ids" {
  description = "AWS 서비스 이름별 Interface VPC Endpoint ID"
  value = {
    for service, endpoint in aws_vpc_endpoint.interface :
    service => endpoint.id
  }
}
