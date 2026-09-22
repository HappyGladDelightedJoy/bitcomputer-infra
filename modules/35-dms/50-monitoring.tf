resource "aws_cloudwatch_metric_alarm" "cdc_latency" {
  for_each            = var.enabled ? toset(["CDCLatencySource", "CDCLatencyTarget"]) : []
  alarm_name          = "${var.name_prefix}-dms-${lower(each.value)}"
  namespace           = "AWS/DMS"
  metric_name         = each.value
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 2
  threshold           = 60
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "breaching"
  alarm_actions       = var.alarm_actions
  ok_actions          = var.alarm_actions
  dimensions = {
    ReplicationInstanceIdentifier = aws_dms_replication_instance.failback[0].replication_instance_id
    ReplicationTaskIdentifier     = aws_dms_replication_task.failback[0].replication_task_id
  }
  tags = var.common_tags
}
