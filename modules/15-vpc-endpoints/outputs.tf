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

output "datadog_privatelink_endpoint_ids" {
  description = "Datadog AP1 PrivateLink Endpoint ID(api·traces·logs·orchestrator). enable_datadog_privatelink=false면 빈 맵"
  value = {
    for key, endpoint in aws_vpc_endpoint.datadog :
    key => endpoint.id
  }
}

output "datadog_privatelink_security_group_id" {
  description = "Datadog PrivateLink Endpoint 전용 Security Group ID. enable_datadog_privatelink=false면 null"
  value       = one(aws_security_group.datadog_vpce[*].id)
}

output "datadog_privatelink_subnet_ids" {
  description = "교차 리전 PrivateLink 를 지원하는 AZ ID 로 고른 Private App Subnet ID. enable_datadog_privatelink=false면 빈 목록"
  value       = local.datadog_privatelink_subnet_ids
}
