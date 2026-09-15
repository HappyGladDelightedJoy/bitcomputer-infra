# VPC Flow Logs. 거부(REJECT)된 흐름만 CloudWatch Logs로 보낸다.
#
# ACCEPT까지 받으면 Endpoint·데이터 서비스 트래픽이 전부 쌓여 로그량 대비 얻는 정보가
# 적다. SG·NACL에 막힌 흐름만 남겨 60-observability의 거부 건수 지표와 조사에 쓴다.
# 로그 형식은 기본(v2 14필드)을 유지한다 - 지표 필터 패턴이 이 필드 순서를 전제한다.
data "aws_caller_identity" "current" {}

data "aws_partition" "current" {}

data "aws_region" "current" {}

resource "aws_cloudwatch_log_group" "flow_logs" {
  count             = var.enable_flow_logs ? 1 : 0
  name              = "/aws/vpc/${var.name_prefix}/flow-logs-reject"
  retention_in_days = var.flow_log_retention_days
  tags              = var.common_tags
}

resource "aws_iam_role" "flow_logs" {
  count       = var.enable_flow_logs ? 1 : 0
  name        = "${var.name_prefix}-vpc-flow-logs"
  description = "VPC Flow Logs delivery to CloudWatch Logs"

  # 혼동된 대리인 방지: 이 계정의 Flow Log만 역할을 맡을 수 있다.
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "vpc-flow-logs.amazonaws.com" }
      Condition = {
        StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id }
        ArnLike      = { "aws:SourceArn" = "arn:${data.aws_partition.current.partition}:ec2:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:vpc-flow-log/*" }
      }
    }]
  })

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-vpc-flow-logs"
  })
}

resource "aws_iam_role_policy" "flow_logs" {
  count = var.enable_flow_logs ? 1 : 0
  name  = "${var.name_prefix}-vpc-flow-logs"
  role  = aws_iam_role.flow_logs[0].id

  # 쓰기는 이 로그 그룹으로만 좁힌다. DescribeLogGroups는 리소스 수준 제한이 없다.
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "WriteRejectFlowLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"]
        Resource = ["${aws_cloudwatch_log_group.flow_logs[0].arn}:*"]
      },
      {
        Sid      = "DescribeLogGroups"
        Effect   = "Allow"
        Action   = ["logs:DescribeLogGroups"]
        Resource = ["*"]
      }
    ]
  })
}

resource "aws_flow_log" "reject" {
  count = var.enable_flow_logs ? 1 : 0

  vpc_id               = aws_vpc.main.id
  traffic_type         = "REJECT"
  log_destination_type = "cloud-watch-logs"
  log_destination      = aws_cloudwatch_log_group.flow_logs[0].arn
  iam_role_arn         = aws_iam_role.flow_logs[0].arn

  # 10분 집계. 거부 건수 경보에는 이 지연이면 충분하고 레코드 수가 적다.
  max_aggregation_interval = 600

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-vpc-flow-logs-reject"
  })

  depends_on = [aws_iam_role_policy.flow_logs]
}
