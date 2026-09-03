# RDS 전용 고객 관리형 KMS 키
#
# AWS 관리형 키(aws/rds)를 쓰지 않는 이유는 회전 주기와 키 정책을 우리가
# 통제하기 위해서다. RDS 하나만 위해 만들지만 이후 스냅샷·읽기 복제본에도
# 같은 키를 재사용할 수 있게 EFS·S3 등 다른 자원과는 분리해 둔다.
resource "aws_kms_key" "rds" {
  description             = "Customer managed key for RDS storage encryption"
  deletion_window_in_days = 30
  enable_key_rotation     = true

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-rds-kms"
  })
}

resource "aws_kms_alias" "rds" {
  name          = "alias/${var.name_prefix}-rds"
  target_key_id = aws_kms_key.rds.key_id
}
