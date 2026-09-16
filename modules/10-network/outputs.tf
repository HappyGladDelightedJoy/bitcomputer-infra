output "vpc_id" {
  description = "Network 모듈에서 생성한 VPC ID"
  value       = aws_vpc.main.id
}

output "vpc_cidr_block" {
  description = "Network 모듈에서 생성한 VPC IPv4 CIDR"
  value       = aws_vpc.main.cidr_block
}

# 입력된 AZ 순서와 동일한 순서로 Private App Subnet ID를 반환
output "private_app_subnet_ids" {
  description = "AZ 순서에 대응하는 Private App Subnet ID 목록"
  value = [
    for az in var.azs : aws_subnet.private_app[az].id
  ]
}

output "private_app_subnet_cidrs" {
  description = "AZ 순서에 대응하는 Private App Subnet CIDR 목록"
  value = [
    for az in var.azs : aws_subnet.private_app[az].cidr_block
  ]
}

output "private_data_subnet_ids" {
  description = "AZ 순서에 대응하는 Private Data Subnet ID 목록"
  value = [
    for az in var.azs : aws_subnet.private_data[az].id
  ]
}

output "private_data_subnet_cidrs" {
  description = "AZ 순서에 대응하는 Private Data Subnet CIDR 목록"
  value = [
    for az in var.azs : aws_subnet.private_data[az].cidr_block
  ]
}

output "internet_gateway_id" {
  description = "CloudFront VPC Origin 조건을 위해 VPC에 부착한 Internet Gateway ID"
  value       = aws_internet_gateway.main.id
}

output "private_app_route_table_id" {
  description = "Private App Subnet 3개가 공통으로 사용하는 Route Table ID"
  value       = aws_route_table.private_app.id
}

output "private_data_route_table_id" {
  description = "Private Data Subnet 3개가 공통으로 사용하는 Route Table ID"
  value       = aws_route_table.private_data.id
}

output "flow_log_group_name" {
  description = "REJECT Flow Log CloudWatch 로그 그룹 이름. 비활성 시 null"
  value       = one(aws_cloudwatch_log_group.flow_logs[*].name)
}
