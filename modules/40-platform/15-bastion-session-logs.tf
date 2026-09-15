# Session Manager 세션 기록을 CloudWatch Logs에 남긴다.
#
# 세션 기본 설정은 계정·리전에 하나뿐인 SSM-SessionManagerRunShell 문서다. dev와 prod가
# 같은 계정·리전을 쓰므로 prod 루트만 켠다. 콘솔에서 기본 설정을 한 번이라도 저장했다면
# 문서가 이미 있으니 루트의 import_session_manager_preferences로 인수한 뒤 켠다.
#
# 세션 화면 출력이 그대로 기록된다. Bastion에서 DB를 조회하면 그 결과도 남는다.
resource "aws_cloudwatch_log_group" "session" {
  count             = var.enable_session_logging ? 1 : 0
  name              = "/aws/ssm/${var.name_prefix}/sessions"
  retention_in_days = var.session_log_retention_days
  tags              = var.common_tags
}

resource "aws_ssm_document" "session_manager_preferences" {
  count           = var.enable_session_logging ? 1 : 0
  name            = "SSM-SessionManagerRunShell"
  document_type   = "Session"
  document_format = "JSON"

  # cloudWatchEncryptionEnabled=true는 KMS로 암호화한 로그 그룹을 요구한다. 이 그룹은
  # 기본 암호화라 false로 둔다 - true면 세션이 시작되지 않는다.
  content = jsonencode({
    schemaVersion = "1.0"
    description   = "Document to hold regional settings for Session Manager"
    sessionType   = "Standard_Stream"
    inputs = {
      s3BucketName                = ""
      s3KeyPrefix                 = ""
      s3EncryptionEnabled         = true
      cloudWatchLogGroupName      = aws_cloudwatch_log_group.session[0].name
      cloudWatchEncryptionEnabled = false
      cloudWatchStreamingEnabled  = true
      kmsKeyId                    = ""
      runAsEnabled                = false
      runAsDefaultUser            = ""
      idleSessionTimeout          = "20"
      maxSessionDuration          = ""
      shellProfile = {
        windows = ""
        linux   = ""
      }
    }
  })

  tags = var.common_tags
}

# SSM Agent가 인스턴스 역할로 로그를 쓴다. 20-security의 bastion_access 정책은 건드리지
# 않고 별도 인라인 정책으로 더한다 - 플래그를 끄면 이 정책만 빠진다.
# 문서가 계정 공용이라 Karpenter 노드 역할에도 같은 권한이 필요하다. 45-karpenter가
# session_log_group_arn 출력을 받아 붙인다. eksctl system 노드그룹 역할은 덮지 않는다(README).
resource "aws_iam_role_policy" "bastion_session_logs" {
  count = var.enable_session_logging ? 1 : 0
  name  = "${var.name_prefix}-bastion-session-logs"
  role  = var.bastion_role_name

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "WriteSessionLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"]
        Resource = ["${aws_cloudwatch_log_group.session[0].arn}:*"]
      },
      {
        Sid      = "FindSessionLogGroup"
        Effect   = "Allow"
        Action   = ["logs:DescribeLogGroups"]
        Resource = ["*"]
      }
    ]
  })
}
