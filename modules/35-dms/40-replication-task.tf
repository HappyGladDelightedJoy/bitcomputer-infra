locals {
  table_mappings = jsonencode({
    rules = [{
      "rule-type"      = "selection"
      "rule-id"        = "1"
      "rule-name"      = "business-tables"
      "object-locator" = { "schema-name" = var.source_database_name, "table-name" = "%" }
      "rule-action"    = "include"
    }]
  })
  task_settings = jsonencode({
    TargetMetadata     = { SupportLobs = true, FullLobMode = false, LimitedSizeLobMode = true, LobMaxSize = 32, BatchApplyEnabled = false }
    FullLoadSettings   = { TargetTablePrepMode = "DO_NOTHING", MaxFullLoadSubTasks = 8, TransactionConsistencyTimeout = 600 }
    Logging            = { EnableLogging = true }
    ValidationSettings = { EnableValidation = true, ValidationMode = "ROW_LEVEL", ThreadCount = 5, PartitionSize = 10000 }
  })
}

resource "aws_dms_replication_task" "failback" {
  count                     = var.enabled ? 1 : 0
  replication_task_id       = "${var.name_prefix}-gcp-failback"
  migration_type            = "full-load-and-cdc"
  replication_instance_arn  = aws_dms_replication_instance.failback[0].replication_instance_arn
  source_endpoint_arn       = aws_dms_endpoint.source[0].endpoint_arn
  target_endpoint_arn       = aws_dms_endpoint.target[0].endpoint_arn
  table_mappings            = local.table_mappings
  replication_task_settings = local.task_settings
  start_replication_task    = false
  tags                      = var.common_tags

  depends_on = [aws_iam_role_policy_attachment.cloudwatch]
}
