# RDS는 이름을 사전에 알 수 있어 로그 그룹을 먼저 만든다. 기존 그룹은 import한다.
resource "aws_cloudwatch_log_group" "rds" {
  for_each          = toset(["error", "slowquery"])
  name              = "/aws/rds/instance/${var.name_prefix}-rds/${each.key}"
  retention_in_days = var.rds_log_retention_days
  tags              = var.common_tags
}

# Amazon MQ는 broker ID가 들어간 로그 그룹을 서비스가 만든다.
# 루트의 import 블록이 기존 그룹을 인수한 뒤 retention만 관리한다.
resource "aws_cloudwatch_log_group" "mq_general" {
  count             = var.mq_log_group_name != "" ? 1 : 0
  name              = var.mq_log_group_name
  retention_in_days = var.mq_log_retention_days
  skip_destroy      = true
  tags              = var.common_tags

  lifecycle {
    precondition {
      condition     = var.mq_log_group_name == "/aws/amazonmq/broker/${aws_mq_broker.main.id}/general"
      error_message = "mq_log_group_name은 이 브로커가 실제로 생성한 로그 그룹이어야 한다."
    }
  }
}
