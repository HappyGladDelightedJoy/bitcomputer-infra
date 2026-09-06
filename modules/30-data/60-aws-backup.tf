resource "aws_backup_vault" "main" {
  name = var.name_prefix

  tags = merge(var.common_tags, {
    Name = var.name_prefix
  })
}

resource "aws_backup_plan" "main" {
  name = "${var.name_prefix}-backup-plan"

  rule {
    rule_name         = "daily"
    target_vault_name = aws_backup_vault.main.name
    schedule          = "cron(0 3 * * ? *)"

    lifecycle {
      delete_after = var.backup_retention_days
    }
  }

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-backup-plan"
  })
}

data "aws_iam_policy_document" "backup_assume_role" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["backup.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "backup" {
  name = "${var.name_prefix}-backup"

  assume_role_policy = data.aws_iam_policy_document.backup_assume_role.json

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-backup"
  })
}

resource "aws_iam_role_policy_attachment" "backup" {
  role       = aws_iam_role.backup.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForBackup"
}

# RDS·EFS는 ARN으로 직접 지정하고, ArangoDB의 EBS는 Terraform이 볼륨 ID를 모른다
# (PVC가 동적으로 만든다) — StorageClass가 붙이는 Backup=true 태그로 선택한다.
# 태그 쪽 매칭이 gitops 레포의 StorageClass tagSpecification과 어긋나면 계획은
# 초록인데 대상이 0건이 되므로 두 값은 반드시 함께 맞춰야 한다.
resource "aws_backup_selection" "main" {
  name         = "${var.name_prefix}-backup-selection"
  plan_id      = aws_backup_plan.main.id
  iam_role_arn = aws_iam_role.backup.arn

  resources = [
    aws_db_instance.main.arn,
    aws_efs_file_system.main.arn,
  ]

  selection_tag {
    type  = "STRINGEQUALS"
    key   = "Backup"
    value = "true"
  }
}
