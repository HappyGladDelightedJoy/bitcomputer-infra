# CloudFront VPC Origin 요구 조건을 충족하기 위해 IGW를 VPC에 부착

# Private Route Table에는 IGW를 향하는 0.0.0.0/0 경로를 만들지 않는다.
# 따라서 IGW가 있어도 Private Subnet에서 외부 인터넷으로 나갈 수 없다.

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-igw"
  })
}

# 세 개의 Private App Subnet이 공통으로 사용할 Route Table

# 인터넷 기본 경로는 추가하지 않는다.
# S3 Gateway Endpoint 경로는 후속 VPC Endpoint 단계에서 연결

resource "aws_route_table" "private_app" {
  vpc_id = aws_vpc.main.id

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-private-app-rt"
  })
}

resource "aws_route_table_association" "private_app" {
  for_each = aws_subnet.private_app

  subnet_id      = each.value.id
  route_table_id = aws_route_table.private_app.id
}

# 세 개의 Private Data Subnet이 공통으로 사용할 Route Table

# App과 Data Route Table을 분리해 이후 Endpoint 및 라우팅 정책을 워크로드 성격에 따라 독립적으로 변경

resource "aws_route_table" "private_data" {
  vpc_id = aws_vpc.main.id

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-private-data-rt"
  })
}

resource "aws_route_table_association" "private_data" {
  for_each = aws_subnet.private_data

  subnet_id      = each.value.id
  route_table_id = aws_route_table.private_data.id
}
