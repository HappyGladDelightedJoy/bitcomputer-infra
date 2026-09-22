resource "aws_dms_endpoint" "source" {
  count                           = var.enabled ? 1 : 0
  endpoint_id                     = "${var.name_prefix}-gcp-source"
  endpoint_type                   = "source"
  engine_name                     = "mysql"
  database_name                   = var.source_database_name
  ssl_mode                        = var.source_certificate_arn == null ? "require" : "verify-ca"
  certificate_arn                 = var.source_certificate_arn
  secrets_manager_access_role_arn = aws_iam_role.secrets[0].arn
  secrets_manager_arn             = var.source_secret_arn
  tags                            = var.common_tags
}

resource "aws_dms_endpoint" "target" {
  count                           = var.enabled ? 1 : 0
  endpoint_id                     = "${var.name_prefix}-aws-target"
  endpoint_type                   = "target"
  engine_name                     = "mysql"
  database_name                   = var.target_database_name
  ssl_mode                        = "require"
  secrets_manager_access_role_arn = aws_iam_role.secrets[0].arn
  secrets_manager_arn             = var.target_secret_arn
  tags                            = var.common_tags
}
