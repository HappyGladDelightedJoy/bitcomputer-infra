# Explicit opt-in. Original CloudFront S3 and WAF CloudWatch storage remain intact.
# Only allowlisted summaries leave AWS; neither raw URI/IP nor arbitrary strings pass.
locals {
  sanitized_edge_sources = var.enable_sanitized_edge_logs ? toset(["cloudfront", "waf"]) : toset([])
  sanitized_edge_backup  = "firehose/datadog-sanitized-edge"
  # AWS CDK DatadogEndpoint.LOGS_AP1 (vendor source, not the metrics intake).
  datadog_logs_ap1_url = "https://aws-kinesis-http-intake.logs.ap1.datadoghq.com/api/v2/logs?dd-protocol=aws-kinesis-firehose"
}

resource "aws_cloudwatch_log_group" "edge_sanitizer" {
  for_each          = local.sanitized_edge_sources
  region            = "us-east-1"
  name              = "/aws/lambda/${var.name_prefix}-${each.key}-log-sanitizer"
  retention_in_days = var.firehose_log_retention_days
  tags              = var.common_tags
}

resource "aws_iam_role" "edge_sanitizer" {
  count = var.enable_sanitized_edge_logs ? 1 : 0
  name  = "${var.name_prefix}-edge-log-sanitizer"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
  tags = var.common_tags
}

resource "aws_iam_role_policy" "edge_sanitizer" {
  count = var.enable_sanitized_edge_logs ? 1 : 0
  name  = "write-own-runtime-logs-only"
  role  = aws_iam_role.edge_sanitizer[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
      Resource = [for group in aws_cloudwatch_log_group.edge_sanitizer : "${group.arn}:log-stream:*"]
    }]
  })
}

resource "aws_lambda_function" "edge_sanitizer" {
  for_each         = local.sanitized_edge_sources
  region           = "us-east-1"
  function_name    = "${var.name_prefix}-${each.key}-log-sanitizer"
  role             = aws_iam_role.edge_sanitizer[0].arn
  runtime          = "python3.13"
  handler          = "edge_log_sanitizer.handler"
  filename         = "${path.module}/assets/edge_log_sanitizer.zip"
  source_code_hash = filebase64sha256("${path.module}/assets/edge_log_sanitizer.zip")
  timeout          = 60
  memory_size      = 256
  publish          = true
  environment {
    variables = { LOG_KIND = each.key }
  }
  # No VPC attachment, production route/SG change, or outbound network code.
  # The execution role has no Secrets Manager, S3, or EC2 permissions.
  tags       = var.common_tags
  depends_on = [aws_iam_role_policy.edge_sanitizer]
}

resource "aws_cloudwatch_log_group" "edge_firehose" {
  for_each          = local.sanitized_edge_sources
  region            = "us-east-1"
  name              = "/aws/kinesisfirehose/${var.name_prefix}-datadog-${each.key}-logs"
  retention_in_days = var.firehose_log_retention_days
  tags              = var.common_tags
}

resource "aws_cloudwatch_log_stream" "edge_http" {
  for_each       = local.sanitized_edge_sources
  region         = "us-east-1"
  name           = "HttpEndpointDelivery"
  log_group_name = aws_cloudwatch_log_group.edge_firehose[each.key].name
}

resource "aws_cloudwatch_log_stream" "edge_backup" {
  for_each       = local.sanitized_edge_sources
  region         = "us-east-1"
  name           = "BackupDelivery"
  log_group_name = aws_cloudwatch_log_group.edge_firehose[each.key].name
}

resource "aws_iam_role" "edge_firehose" {
  count = var.enable_sanitized_edge_logs ? 1 : 0
  name  = "${var.name_prefix}-datadog-edge-log-firehose"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "firehose.amazonaws.com" }
    }]
  })
  tags = var.common_tags
}

resource "aws_iam_role_policy" "edge_firehose" {
  count = var.enable_sanitized_edge_logs ? 1 : 0
  name  = "sanitized-edge-delivery"
  role  = aws_iam_role.edge_firehose[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "LocateBackupBucket", Effect = "Allow"
        Action = ["s3:GetBucketLocation", "s3:ListBucket", "s3:ListBucketMultipartUploads"], Resource = var.logs_bucket_arn
      },
      {
        Sid      = "AWSOnlyFailureBackup", Effect = "Allow"
        Action   = ["s3:AbortMultipartUpload", "s3:GetObject", "s3:PutObject"]
        Resource = "${var.logs_bucket_arn}/${local.sanitized_edge_backup}/*"
      },
      {
        Sid      = "ReadExistingRegionalKey", Effect = "Allow", Action = "secretsmanager:GetSecretValue"
        Resource = data.aws_secretsmanager_secret.firehose["us_east_1"].arn
      },
      {
        Sid      = "SanitizeBeforeDelivery", Effect = "Allow"
        Action   = ["lambda:InvokeFunction", "lambda:GetFunctionConfiguration"]
        Resource = [for function in aws_lambda_function.edge_sanitizer : function.qualified_arn]
      },
      {
        Sid      = "WriteDeliveryErrors", Effect = "Allow", Action = "logs:PutLogEvents"
        Resource = [for group in aws_cloudwatch_log_group.edge_firehose : "${group.arn}:log-stream:*"]
      }
    ]
  })
}

resource "aws_kinesis_firehose_delivery_stream" "edge_logs" {
  for_each    = local.sanitized_edge_sources
  region      = "us-east-1"
  name        = "${var.name_prefix}-datadog-${each.key}-logs"
  destination = "http_endpoint"
  http_endpoint_configuration {
    name               = "Datadog logs AP1 - sanitized ${each.key}"
    url                = local.datadog_logs_ap1_url
    role_arn           = aws_iam_role.edge_firehose[0].arn
    buffering_size     = 2
    buffering_interval = 60
    retry_duration     = 300
    s3_backup_mode     = "FailedDataOnly"
    secrets_manager_configuration {
      enabled    = true
      secret_arn = data.aws_secretsmanager_secret.firehose["us_east_1"].arn
      role_arn   = aws_iam_role.edge_firehose[0].arn
    }
    processing_configuration {
      enabled = true
      processors {
        type = "Lambda"
        parameters {
          parameter_name  = "LambdaArn"
          parameter_value = aws_lambda_function.edge_sanitizer[each.key].qualified_arn
        }
        parameters {
          parameter_name  = "BufferSizeInMBs"
          parameter_value = "0.2"
        }
        # AWS defaults: 60-second Lambda buffer and 3 retries. The provider
        # omits these defaults during refresh; declaring them causes perpetual diffs.
      }
    }
    request_configuration {
      content_encoding = "GZIP"
      common_attributes {
        name  = "source"
        value = each.key
      }
      common_attributes {
        name  = "service"
        value = "${var.name_prefix}-${each.key}"
      }
      common_attributes {
        name  = "env"
        value = var.common_tags["Environment"]
      }
      common_attributes {
        name  = "sanitization"
        value = "edge-allowlist-v1"
      }
    }
    cloudwatch_logging_options {
      enabled         = true
      log_group_name  = aws_cloudwatch_log_group.edge_firehose[each.key].name
      log_stream_name = aws_cloudwatch_log_stream.edge_http[each.key].name
    }
    s3_configuration {
      role_arn            = aws_iam_role.edge_firehose[0].arn
      bucket_arn          = var.logs_bucket_arn
      prefix              = "${local.sanitized_edge_backup}/${each.key}/failed/"
      error_output_prefix = "${local.sanitized_edge_backup}/${each.key}/errors/!{firehose:error-output-type}/"
      buffering_size      = 5
      buffering_interval  = 300
      compression_format  = "GZIP"
      cloudwatch_logging_options {
        enabled         = true
        log_group_name  = aws_cloudwatch_log_group.edge_firehose[each.key].name
        log_stream_name = aws_cloudwatch_log_stream.edge_backup[each.key].name
      }
    }
  }
  tags       = merge(var.common_tags, each.key == "cloudfront" ? { LogDeliveryEnabled = "true" } : {})
  depends_on = [aws_iam_role_policy.edge_firehose]
}

# Reuse the existing source; do not replace its original S3 delivery.
# AWS creates/reuses AWSServiceRoleForLogDelivery for the tagged Firehose.
resource "aws_cloudwatch_log_delivery_destination" "sanitized_cloudfront" {
  count         = var.enable_sanitized_edge_logs ? 1 : 0
  region        = "us-east-1"
  name          = "${var.name_prefix}-cloudfront-datadog-sanitized"
  output_format = "json"
  delivery_destination_configuration {
    destination_resource_arn = aws_kinesis_firehose_delivery_stream.edge_logs["cloudfront"].arn
  }
  tags = var.common_tags
}

resource "aws_cloudwatch_log_delivery" "sanitized_cloudfront" {
  count                    = var.enable_sanitized_edge_logs ? 1 : 0
  region                   = "us-east-1"
  delivery_source_name     = var.edge_cloudfront_delivery_source_name
  delivery_destination_arn = aws_cloudwatch_log_delivery_destination.sanitized_cloudfront[0].arn
  # Exclude URI, query, cookies, IP, referer, user agent, and request identifiers
  # even before Lambda; Lambda additionally enforces types/value allowlists.
  record_fields = ["date", "time", "cs-method", "sc-status", "time-taken"]
  tags          = var.common_tags
}

resource "aws_iam_role" "waf_logs_subscription" {
  count = var.enable_sanitized_edge_logs ? 1 : 0
  name  = "${var.name_prefix}-waf-sanitized-log-subscription"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "logs.amazonaws.com" }
      Condition = {
        StringEquals = { "aws:SourceAccount" = local.account_id }
        ArnLike = { "aws:SourceArn" = [
          "arn:${local.partition}:logs:us-east-1:${local.account_id}:log-group:${var.edge_waf_log_group_name}",
          "arn:${local.partition}:logs:us-east-1:${local.account_id}:log-group:${var.edge_waf_log_group_name}:*"
        ] }
      }
    }]
  })
  tags = var.common_tags
}

resource "aws_iam_role_policy" "waf_logs_subscription" {
  count = var.enable_sanitized_edge_logs ? 1 : 0
  name  = "put-waf-logs-only"
  role  = aws_iam_role.waf_logs_subscription[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow", Action = ["firehose:PutRecord", "firehose:PutRecordBatch"]
      Resource = aws_kinesis_firehose_delivery_stream.edge_logs["waf"].arn
    }]
  })
}

resource "aws_cloudwatch_log_subscription_filter" "sanitized_waf" {
  count           = var.enable_sanitized_edge_logs ? 1 : 0
  region          = "us-east-1"
  name            = "${var.name_prefix}-datadog-sanitized-waf"
  log_group_name  = var.edge_waf_log_group_name
  filter_pattern  = ""
  destination_arn = aws_kinesis_firehose_delivery_stream.edge_logs["waf"].arn
  role_arn        = aws_iam_role.waf_logs_subscription[0].arn
  depends_on      = [aws_iam_role_policy.waf_logs_subscription]
}

resource "aws_cloudwatch_metric_alarm" "edge_logs_delivery_failed" {
  for_each            = local.sanitized_edge_sources
  region              = "us-east-1"
  alarm_name          = "${var.name_prefix}-${each.key}-sanitized-logs-delivery"
  alarm_description   = "A Datadog sanitized log delivery failed; inspect AWS-only backups"
  namespace           = "AWS/Firehose"
  metric_name         = "DeliveryToHttpEndpoint.Success"
  dimensions          = { DeliveryStreamName = aws_kinesis_firehose_delivery_stream.edge_logs[each.key].name }
  statistic           = "Minimum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 1
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [data.aws_sns_topic.alarms["us_east_1"].arn]
  tags                = var.common_tags
}

resource "aws_cloudwatch_log_metric_filter" "edge_logs_rejected" {
  for_each       = local.sanitized_edge_sources
  region         = "us-east-1"
  name           = "${var.name_prefix}-${each.key}-sanitizer-rejected"
  log_group_name = aws_cloudwatch_log_group.edge_sanitizer[each.key].name
  pattern        = "{ $.sanitizer_failed_records = * }"
  metric_transformation {
    name          = "${var.name_prefix}-${each.key}-SanitizerRejectedRecords"
    namespace     = "EMR/Logs"
    value         = "$.sanitizer_failed_records"
    default_value = 0
    unit          = "Count"
  }
}

resource "aws_cloudwatch_metric_alarm" "edge_logs_transform_failed" {
  for_each            = local.sanitized_edge_sources
  region              = "us-east-1"
  alarm_name          = "${var.name_prefix}-${each.key}-log-sanitizer-failed"
  alarm_description   = "Sanitization failure; unprocessed records stay in AWS, never bypass transform"
  namespace           = "EMR/Logs"
  metric_name         = "${var.name_prefix}-${each.key}-SanitizerRejectedRecords"
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [data.aws_sns_topic.alarms["us_east_1"].arn]
  tags                = var.common_tags
  depends_on          = [aws_cloudwatch_log_metric_filter.edge_logs_rejected]
}
