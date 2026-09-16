# 경보는 같은 리전의 SNS 로만 보낼 수 있어 토픽도 리전마다 둔다. 구독은 손으로 붙인다.
resource "aws_sns_topic" "alarms" {
  for_each = local.delivery_regions

  region = each.value.region
  name   = "${var.name_prefix}-observability-alarms"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-observability-alarms"
  })
}

# 전달 시도 중 하나라도 전부 실패하면 Minimum 이 0 이 된다. 15분 내내 그러면 끊긴 것이다.
resource "aws_cloudwatch_metric_alarm" "firehose_delivery_success" {
  for_each = local.delivery_regions

  region              = each.value.region
  alarm_name          = "${var.name_prefix}-datadog-firehose-delivery"
  alarm_description   = "Firehose to Datadog AP1 failed every delivery attempt for 15 minutes"
  namespace           = "AWS/Firehose"
  metric_name         = "DeliveryToHttpEndpoint.Success"
  dimensions          = { DeliveryStreamName = aws_kinesis_firehose_delivery_stream.datadog[each.key].name }
  statistic           = "Minimum"
  period              = 300
  evaluation_periods  = 3
  threshold           = 0
  comparison_operator = "LessThanOrEqualToThreshold"
  treat_missing_data  = each.value.missing_data
  alarm_actions       = [aws_sns_topic.alarms[each.key].arn]
  ok_actions          = [aws_sns_topic.alarms[each.key].arn]
  tags                = var.common_tags
}

resource "aws_cloudwatch_metric_alarm" "firehose_data_freshness" {
  for_each = local.delivery_regions

  region              = each.value.region
  alarm_name          = "${var.name_prefix}-datadog-firehose-freshness"
  alarm_description   = "Oldest record in the Datadog Firehose is older than the freshness threshold"
  namespace           = "AWS/Firehose"
  metric_name         = "DeliveryToHttpEndpoint.DataFreshness"
  dimensions          = { DeliveryStreamName = aws_kinesis_firehose_delivery_stream.datadog[each.key].name }
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 3
  threshold           = var.firehose_freshness_threshold_seconds
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarms[each.key].arn]
  ok_actions          = [aws_sns_topic.alarms[each.key].arn]
  tags                = var.common_tags
}

resource "aws_cloudwatch_metric_alarm" "cloudtrail_access_denied" {
  count = contains(keys(local.log_metric_filters), "cloudtrail-access-denied") ? 1 : 0

  alarm_name          = "${var.name_prefix}-cloudtrail-access-denied"
  alarm_description   = "CloudTrail AccessDenied surge in 5 minutes"
  namespace           = local.log_metric_namespace
  metric_name         = local.log_metric_filters["cloudtrail-access-denied"].metric
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = var.cloudtrail_access_denied_threshold
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarms["primary"].arn]
  ok_actions          = [aws_sns_topic.alarms["primary"].arn]
  tags                = var.common_tags

  depends_on = [aws_cloudwatch_log_metric_filter.this]
}

resource "aws_cloudwatch_metric_alarm" "eks_audit_forbidden" {
  count = var.enable_cluster_log_filters ? 1 : 0

  alarm_name          = "${var.name_prefix}-eks-audit-forbidden"
  alarm_description   = "EKS audit 403 surge in 5 minutes"
  namespace           = local.log_metric_namespace
  metric_name         = local.cluster_log_metric_filters["eks-audit-forbidden"].metric
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = var.eks_audit_forbidden_threshold
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alarms["primary"].arn]
  ok_actions          = [aws_sns_topic.alarms["primary"].arn]
  tags                = var.common_tags

  depends_on = [aws_cloudwatch_log_metric_filter.this]
}
