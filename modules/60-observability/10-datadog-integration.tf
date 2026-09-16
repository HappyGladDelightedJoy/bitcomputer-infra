# Datadog AP1 이 태그·메타데이터·2시간 넘게 늦는 지표를 폴링할 때 맡는 역할.
#
# 지표 본체는 25-metric-streams.tf 가 밀어 보낸다. 로그 원문은 AWS 에 두므로
# Datadog 공식 정책의 로그 구독·S3 객체 읽기·SNS 발행 권한은 넣지 않는다.
# External ID 는 Datadog 콘솔에서 받는다. 비어 있으면 역할을 만들지 않는다.
locals {
  datadog_integration_enabled = local.enabled && var.datadog_external_id != ""
}

resource "aws_iam_role" "datadog_integration" {
  count = local.datadog_integration_enabled ? 1 : 0

  name                 = "${var.name_prefix}-datadog-integration"
  description          = "Read-only role Datadog AP1 assumes for tags, metadata and delayed CloudWatch metrics"
  max_session_duration = 3600

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DatadogAssumeRole"
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { AWS = "arn:${local.partition}:iam::${var.datadog_aws_account_id}:root" }
      Condition = { StringEquals = { "sts:ExternalId" = var.datadog_external_id } }
    }]
  })

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-datadog-integration"
  })
}

resource "aws_iam_role_policy" "datadog_integration" {
  count = local.datadog_integration_enabled ? 1 : 0

  name = "${var.name_prefix}-datadog-integration-read"
  role = aws_iam_role.datadog_integration[0].id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid    = "ReadMetricsTagsAndMetadata"
      Effect = "Allow"
      Action = [
        "account:GetAccountInformation",
        "autoscaling:Describe*",
        "cloudfront:GetDistributionConfig",
        "cloudfront:ListDistributions",
        "cloudwatch:Describe*",
        "cloudwatch:Get*",
        "cloudwatch:List*",
        "ec2:Describe*",
        "eks:DescribeCluster",
        "eks:ListClusters",
        "elasticache:Describe*",
        "elasticache:List*",
        "elasticfilesystem:DescribeAccessPoints",
        "elasticfilesystem:DescribeFileSystems",
        "elasticfilesystem:DescribeTags",
        "elasticloadbalancing:Describe*",
        "health:DescribeAffectedEntities",
        "health:DescribeEventDetails",
        "health:DescribeEvents",
        "iam:ListAccountAliases",
        "logs:DescribeLogGroups",
        "rds:Describe*",
        "rds:List*",
        "s3:GetBucketLocation",
        "s3:GetBucketTagging",
        "s3:ListAllMyBuckets",
        "sqs:ListQueues",
        "tag:GetResources",
        "tag:GetTagKeys",
        "tag:GetTagValues",
      ]
      Resource = "*"
    }]
  })
}
