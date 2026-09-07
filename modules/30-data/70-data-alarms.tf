locals {
  rds_alarms = var.enable_data_alarms ? {
    cpu     = { metric = "CPUUtilization", threshold = 80, comparison = "GreaterThanThreshold" }
    storage = { metric = "FreeStorageSpace", threshold = 5 * 1024 * 1024 * 1024, comparison = "LessThanThreshold" }
  } : {}
}

resource "aws_cloudwatch_metric_alarm" "rds" {
  for_each            = local.rds_alarms
  alarm_name          = "${var.name_prefix}-rds-${each.key}"
  alarm_description   = "RDS ${each.value.metric}; 5 minute periods, 3 consecutive breaches"
  namespace           = "AWS/RDS"
  metric_name         = each.value.metric
  statistic           = "Average"
  period              = 300
  evaluation_periods  = 3
  threshold           = each.value.threshold
  comparison_operator = each.value.comparison
  dimensions          = { DBInstanceIdentifier = aws_db_instance.main.identifier }
  treat_missing_data  = "missing"
  alarm_actions       = var.data_alarm_actions
  ok_actions          = var.data_alarm_actions
  tags                = var.common_tags
}
