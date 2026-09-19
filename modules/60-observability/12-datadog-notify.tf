# Datadog 모니터 알림을 CloudWatch 경보와 같은 SNS 토픽으로 보낸다(@sns-<토픽 이름>).
# 읽기 정책(10-datadog-integration.tf)과 나눠, 쓰기 권한이 어디에 있는지 한눈에 보이게 한다.
# 토픽 목록 조회는 Datadog SNS 통합이 알림 대상 토픽을 찾는 데 쓴다.
resource "aws_iam_role_policy" "datadog_notify" {
  count = local.datadog_integration_enabled ? 1 : 0

  name = "${var.name_prefix}-datadog-integration-notify"
  role = aws_iam_role.datadog_integration[0].id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ListTopics"
        Effect   = "Allow"
        Action   = ["sns:ListTopics"]
        Resource = "*"
      },
      {
        Sid      = "PublishAlarms"
        Effect   = "Allow"
        Action   = ["sns:Publish"]
        Resource = data.aws_sns_topic.alarms["primary"].arn
      },
    ]
  })
}
