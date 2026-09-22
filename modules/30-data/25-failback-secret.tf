resource "aws_secretsmanager_secret" "dms_failback_target" {
  count                   = var.enable_failback_target ? 1 : 0
  name                    = "${var.name_prefix}/failback/dms-target"
  description             = "DMS-format RDS target credential; value is populated out of band"
  kms_key_id              = var.rds_kms_key_arn
  recovery_window_in_days = 30
  tags                    = var.common_tags

  lifecycle { prevent_destroy = true }
}
