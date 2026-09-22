data "aws_iam_policy_document" "assume_dms" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["dms.amazonaws.com"]
    }
  }
}

# DMS replication instances require this account-level role name to create and
# manage ENIs in the selected private subnets.
resource "aws_iam_role" "vpc" {
  count              = var.enabled ? 1 : 0
  name               = "dms-vpc-role"
  assume_role_policy = data.aws_iam_policy_document.assume_dms.json
  tags               = var.common_tags
}

resource "aws_iam_role_policy_attachment" "vpc" {
  count      = var.enabled ? 1 : 0
  role       = aws_iam_role.vpc[0].name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/service-role/AmazonDMSVPCManagementRole"
}

resource "aws_iam_role" "secrets" {
  count              = var.enabled ? 1 : 0
  name               = "${var.name_prefix}-dms-failback-secrets"
  assume_role_policy = data.aws_iam_policy_document.assume_dms.json
  tags               = var.common_tags
}

data "aws_iam_policy_document" "secrets" {
  count = var.enabled ? 1 : 0
  statement {
    actions   = ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"]
    resources = compact([var.source_secret_arn, var.target_secret_arn])
  }
  statement {
    actions   = ["kms:Decrypt"]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["secretsmanager.${data.aws_region.current.region}.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy" "secrets" {
  count  = var.enabled ? 1 : 0
  name   = "read-failback-endpoint-secrets"
  role   = aws_iam_role.secrets[0].id
  policy = data.aws_iam_policy_document.secrets[0].json
}

data "aws_region" "current" {}

resource "aws_iam_role" "cloudwatch" {
  count              = var.enabled ? 1 : 0
  name               = "dms-cloudwatch-logs-role"
  assume_role_policy = data.aws_iam_policy_document.assume_dms.json
  tags               = var.common_tags
}

resource "aws_iam_role_policy_attachment" "cloudwatch" {
  count      = var.enabled ? 1 : 0
  role       = aws_iam_role.cloudwatch[0].name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/service-role/AmazonDMSCloudWatchLogsRole"
}

data "aws_partition" "current" {}
