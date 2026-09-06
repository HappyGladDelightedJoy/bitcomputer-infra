resource "aws_backup_vault" "main" {
  name = var.name_prefix

  lifecycle {
    prevent_destroy = true
  }

  tags = merge(var.common_tags, {
    Name = var.name_prefix
  })
}

resource "aws_backup_plan" "main" {
  name = "${var.name_prefix}-backup-plan"

  rule {
    rule_name         = "daily"
    target_vault_name = aws_backup_vault.main.name
    schedule          = var.backup_schedule
    start_window      = var.backup_start_window
    completion_window = var.backup_completion_window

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


# 명시 자원은 태그와 무관하게 백업한다.
resource "aws_backup_selection" "main" {
  name         = "${var.name_prefix}-backup-selection"
  plan_id      = aws_backup_plan.main.id
  iam_role_arn = aws_iam_role.backup.arn
  resources    = [aws_db_instance.main.arn, aws_efs_file_system.main.arn]
  depends_on   = [aws_iam_role_policy_attachment.backup]
}

data "aws_region" "current" {}
data "aws_partition" "current" {}

# 계정/리전의 EBS 볼륨 중 지정 태그가 붙은 것만 선택한다(ARN AND 태그).
# dev의 Backup=dev와 prod의 Backup=true를 GitOps StorageClass에서도 구분한다.
resource "aws_backup_selection" "ebs" {
  name         = "${var.name_prefix}-ebs-selection"
  plan_id      = aws_backup_plan.main.id
  iam_role_arn = aws_iam_role.backup.arn
  resources    = ["arn:${data.aws_partition.current.partition}:ec2:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:volume/*"]
  condition {
    string_equals {
      key   = "aws:ResourceTag/${var.backup_selection_tag_key}"
      value = var.backup_selection_tag_value
    }
  }
  depends_on = [aws_iam_role_policy_attachment.backup]
}

# 정기 백업 역할과 복원 역할을 분리한다. 복원 실행자는 별도 iam:PassRole이 필요하다.
resource "aws_iam_role" "restore" {
  name               = "${var.name_prefix}-restore"
  assume_role_policy = data.aws_iam_policy_document.backup_assume_role.json
  tags               = var.common_tags
}

resource "aws_iam_role_policy_attachment" "restore" {
  role       = aws_iam_role.restore.name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForRestores"
}
