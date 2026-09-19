# CloudWatch Metric Stream -> Firehose -> Datadog AP1.
#
# Datadog API 폴링은 커스텀 지표를 Average 로만 가져와 필터 카운트(Sum)를 잃는다.
# 스트림은 Sum·SampleCount 를 그대로 넘긴다. Datadog 이 스트림을 감지하면 해당
# 네임스페이스 폴링을 스스로 멈춘다.
#
# 전달 실패분만 30-data 로그 버킷의 firehose/ 아래에 남긴다. us-east-1 Firehose 도
# 서울 버킷에 쓴다 - Firehose 는 S3 전역 엔드포인트로 쓰고, 서울은 전역 엔드포인트를
# 지원하는 리전이다. 버킷 정책은 바꾸지 않는다(같은 계정 역할의 IAM 정책으로 충분하다).
locals {
  firehose_backup_prefix = "firehose/datadog-metrics"
}

resource "aws_iam_role" "firehose" {
  count = local.enabled ? 1 : 0

  name        = "${var.name_prefix}-datadog-firehose"
  description = "Firehose delivery role for the Datadog metric streams"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "FirehoseAssumeRole"
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "firehose.amazonaws.com" }
    }]
  })

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-datadog-firehose"
  })
}

resource "aws_iam_role_policy" "firehose" {
  count = local.enabled ? 1 : 0

  name = "${var.name_prefix}-datadog-firehose"
  role = aws_iam_role.firehose[0].id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ListBackupBucket"
        Effect   = "Allow"
        Action   = ["s3:GetBucketLocation", "s3:ListBucket", "s3:ListBucketMultipartUploads"]
        Resource = var.logs_bucket_arn
      },
      {
        Sid      = "WriteFailedDeliveries"
        Effect   = "Allow"
        Action   = ["s3:AbortMultipartUpload", "s3:GetObject", "s3:PutObject"]
        Resource = "${var.logs_bucket_arn}/firehose/*"
      },
      {
        Sid      = "ReadDatadogApiKey"
        Effect   = "Allow"
        Action   = "secretsmanager:GetSecretValue"
        Resource = [for key, secret in data.aws_secretsmanager_secret.firehose : secret.arn]
      },
      {
        Sid      = "WriteDeliveryErrors"
        Effect   = "Allow"
        Action   = "logs:PutLogEvents"
        Resource = [for key, group in aws_cloudwatch_log_group.firehose : "${group.arn}:log-stream:*"]
      },
    ]
  })
}

resource "aws_cloudwatch_log_group" "firehose" {
  for_each = local.delivery_regions

  region            = each.value.region
  name              = "/aws/kinesisfirehose/${var.name_prefix}-datadog-metrics"
  retention_in_days = var.firehose_log_retention_days
  tags              = var.common_tags
}

resource "aws_cloudwatch_log_stream" "firehose_http" {
  for_each = local.delivery_regions

  region         = each.value.region
  name           = "HttpEndpointDelivery"
  log_group_name = aws_cloudwatch_log_group.firehose[each.key].name
}

resource "aws_cloudwatch_log_stream" "firehose_backup" {
  for_each = local.delivery_regions

  region         = each.value.region
  name           = "BackupDelivery"
  log_group_name = aws_cloudwatch_log_group.firehose[each.key].name
}

resource "aws_kinesis_firehose_delivery_stream" "datadog" {
  for_each = local.delivery_regions

  region      = each.value.region
  name        = "${var.name_prefix}-datadog-metrics"
  destination = "http_endpoint"

  http_endpoint_configuration {
    name     = "Datadog metrics AP1"
    url      = var.datadog_metrics_intake_url
    role_arn = aws_iam_role.firehose[0].arn

    # Datadog CloudFormation 템플릿과 같은 값. 4MB·60초·재시도 60초.
    buffering_size     = 4
    buffering_interval = 60
    retry_duration     = 60
    s3_backup_mode     = "FailedDataOnly"

    secrets_manager_configuration {
      enabled    = true
      secret_arn = data.aws_secretsmanager_secret.firehose[each.key].arn
      role_arn   = aws_iam_role.firehose[0].arn
    }

    request_configuration {
      content_encoding = "GZIP"
    }

    cloudwatch_logging_options {
      enabled         = true
      log_group_name  = aws_cloudwatch_log_group.firehose[each.key].name
      log_stream_name = aws_cloudwatch_log_stream.firehose_http[each.key].name
    }

    s3_configuration {
      role_arn            = aws_iam_role.firehose[0].arn
      bucket_arn          = var.logs_bucket_arn
      prefix              = "${local.firehose_backup_prefix}/${each.value.region}/"
      error_output_prefix = "${local.firehose_backup_prefix}-error/${each.value.region}/"
      buffering_size      = 5
      buffering_interval  = 300
      compression_format  = "GZIP"

      cloudwatch_logging_options {
        enabled         = true
        log_group_name  = aws_cloudwatch_log_group.firehose[each.key].name
        log_stream_name = aws_cloudwatch_log_stream.firehose_backup[each.key].name
      }
    }
  }

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-datadog-metrics"
  })

  # 생성할 때 Firehose 가 역할과 버킷 접근을 확인한다. 정책이 먼저 붙어 있어야 한다.
  depends_on = [aws_iam_role_policy.firehose]
}

resource "aws_iam_role" "metric_stream" {
  count = local.enabled ? 1 : 0

  name        = "${var.name_prefix}-metric-stream"
  description = "CloudWatch metric stream role that writes to the Datadog Firehose streams"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "CloudWatchMetricStreamsAssumeRole"
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "streams.metrics.cloudwatch.amazonaws.com" }
    }]
  })

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-metric-stream"
  })
}

resource "aws_iam_role_policy" "metric_stream" {
  count = local.enabled ? 1 : 0

  name = "${var.name_prefix}-metric-stream-firehose"
  role = aws_iam_role.metric_stream[0].id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid      = "PutToDatadogFirehose"
      Effect   = "Allow"
      Action   = ["firehose:PutRecord", "firehose:PutRecordBatch"]
      Resource = [for key, stream in aws_kinesis_firehose_delivery_stream.datadog : stream.arn]
    }]
  })
}

resource "aws_cloudwatch_metric_stream" "datadog" {
  for_each = local.delivery_regions

  region        = each.value.region
  name          = "${var.name_prefix}-datadog"
  firehose_arn  = aws_kinesis_firehose_delivery_stream.datadog[each.key].arn
  role_arn      = aws_iam_role.metric_stream[0].arn
  output_format = "opentelemetry1.0"

  include_linked_accounts_metrics = false

  dynamic "include_filter" {
    for_each = toset(each.value.namespaces)
    content {
      namespace = include_filter.value
    }
  }

  # ALB 응답 시간 백분위. Datadog 템플릿이 스트림에 더하는 통계와 같다.
  dynamic "statistics_configuration" {
    for_each = contains(each.value.namespaces, "AWS/ApplicationELB") ? [1] : []
    content {
      additional_statistics = ["p50", "p90", "p95", "p99"]
      include_metric {
        namespace   = "AWS/ApplicationELB"
        metric_name = "TargetResponseTime"
      }
    }
  }

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-datadog"
  })

  depends_on = [aws_iam_role_policy.metric_stream]
}
