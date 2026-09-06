# ═══════════════════════════════════════════════════════════════════
# IAM Role
# ═══════════════════════════════════════════════════════════════════

data "aws_region" "backup" {}

data "aws_partition" "backup" {}

# AWS Backup 이 사용자 리소스에 접근해 스냅샷을 뜨고 vault 에 저장하기 위한 역할.
# 관리형 정책 두 개(백업/복원)를 붙이면 EBS 를 포함한 대부분 서비스에 충분하다.
# S3·DynamoDB 등 일부 서비스는 추가 권한이 필요하지만 현재 스코프는 EBS 뿐.
data "aws_iam_policy_document" "backup_assume" {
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
  name               = "${var.name_prefix}-backup-role"
  assume_role_policy = data.aws_iam_policy_document.backup_assume.json

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-backup-role"
  })
}

resource "aws_iam_role_policy_attachment" "backup" {
  role       = aws_iam_role.backup.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForBackup"
}


/*
resource "aws_iam_role_policy_attachment" "restore" {
  role       = aws_iam_role.backup.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForRestores"
}
*/
# restore policy 는 AWS Backup 콘솔에서 복원 버튼을 눌러 복원할 때만 필요하다.
# Terraform apply 시에는 필요 없지만 혹시몰라 기재.

# ═══════════════════════════════════════════════════════════════════

# 스냅샷이 실제로 쌓이는 저장소.
#
# 이유: prevent_destroy 는 실수로 vault 를 지워 그 안의 recovery point 를
#       모두 잃는 사고를 막는다. vault 는 안이 비어야만 삭제되므로 방어선이 하나 더 있어야 안전하다.
resource "aws_backup_vault" "main" {
  name = "${var.name_prefix}-vault"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-vault"
  })

  lifecycle {
    prevent_destroy = true
  }
}


# ═══════════════════════════════════════════════════════════════════
# Backup Plan
# ═══════════════════════════════════════════════════════════════════

# 언제, 얼마나 자주, 얼마나 오래 백업할지 정의.
#
# 이유: 운영 중 쌓인 피드백 이력이 유일한 "백업뿐" 데이터이므로 daily 한
#       개 규칙으로 충분하다. 처방 그래프·합성 케이스·X-ray 코퍼스는 재적재
#       경로가 있어 백업 대상이 아니다.
#       규정·감사 요구가 생기면 weekly/monthly rule 을 rule 블록 추가로
#       계층화한다 (최근은 자주·짧게, 오래된 것은 드물게·길게).
resource "aws_backup_plan" "main" {
  name = "${var.name_prefix}-plan"

  rule {
    rule_name         = "daily"
    target_vault_name = aws_backup_vault.main.name
    schedule          = var.backup_schedule

    start_window      = var.backup_start_window
    completion_window = var.backup_completion_window
    # window: 백업 시작/완료 제한 시간. 스케줄 시각 이후 이 시간 안에 시작/완료되지 않으면 실패 처리.
    # window를 설정하지 않을 경우 AWS 기본값이 적용된다. (start: 60분, completion: 8시간)

    lifecycle {
      delete_after = var.backup_retention_days
    }
  }

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-plan"
  })
}


# ═══════════════════════════════════════════════════════════════════
# Backup Selection
# ═══════════════════════════════════════════════════════════════════

# EBS 볼륨은 ArangoDB PVC 가 동적으로 만들기 때문에 Terraform 이
# 볼륨 ID 를 모른다. 태그로 선택하는 것 외에 다른 방법이 없다.
#
# GitOps 레포의 StorageClass 에 tagSpecification 으로
# {backup_selection_tag_key} = {backup_selection_tag_value} 태그가 붙도록
# 설정되어 있어야 한다.
#
# 이 두 값이 어긋나면:
#   - apply 는 성공한다
#   - 콘솔에서 plan/selection 은 초록으로 보인다
#   - 그러나 실제 백업 대상은 0 건
#   - 복원을 시도할 때까지 아무도 모른다
#
# 검증 절차:
#   1. 볼륨 생성 후:
#      aws ec2 describe-volumes --filters "Name=tag:${key},Values=${value}"
#   2. 스케줄 시각 이후:
#      aws backup list-backup-jobs --by-backup-vault-name ${vault_name}
#      → RUNNING/COMPLETED 이 리소스별로 존재해야 정상
#   3. 분기 1 회 복원 리허설
#      EBS 스냅샷은 crash-consistent 이므로 ArangoDB WAL 이 실제로 정상
#      복구하는지는 해 봐야 안다.

resource "aws_backup_selection" "main" {
  name         = "${var.name_prefix}-backup-selection"
  iam_role_arn = aws_iam_role.backup.arn
  plan_id      = aws_backup_plan.main.id

  # 현재 계정·리전의 EBS 중 지정된 백업 태그가 있는 볼륨만 선택한다.
  resources = [
    "arn:${data.aws_partition.backup.partition}:ec2:${data.aws_region.backup.region}:${data.aws_caller_identity.current.account_id}:volume/*"
  ]

  condition {
    string_equals {
      key   = "aws:ResourceTag/${var.backup_selection_tag_key}"
      value = var.backup_selection_tag_value
    }
  }

  depends_on = [
    aws_iam_role_policy_attachment.backup
  ]
}
