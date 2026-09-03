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
