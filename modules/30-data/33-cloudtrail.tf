# 관리 이벤트 trail. S3는 CloudTrail의 필수 목적지이고, 경보·조회용으로 CloudWatch Logs에도 보낸다.
# 버킷 정책의 aws:SourceArn을 정확한 trail ARN에 묶으려고 로그 버킷과 같은 모듈에 둔다.
# 다중 리전으로 둔다. IAM 같은 전역 서비스 이벤트는 us-east-1에만 기록되기 때문이다.
# dev와 prod가 같은 계정이라 dev 활동도 담긴다. 계정 단위 싱글턴이라 dev 루트는 켜지 않는다.
# 계정에 관리 이벤트 trail이 이미 있으면 이 trail은 두 번째 사본이라 과금된다.
locals {
  cloudtrail_name          = "${var.name_prefix}-management"
  cloudtrail_s3_key_prefix = "cloudtrail"
  cloudtrail_arn           = "arn:${data.aws_partition.current.partition}:cloudtrail:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:trail/${local.cloudtrail_name}"
}

resource "aws_cloudwatch_log_group" "cloudtrail" {
  count             = var.enable_cloudtrail ? 1 : 0
  name              = "/aws/cloudtrail/${local.cloudtrail_name}"
  retention_in_days = var.cloudtrail_log_retention_days
  tags              = var.common_tags
}

# CloudTrail이 신뢰 정책 조건 키(SourceArn 등)를 넘기는지 문서화되어 있지 않아 조건을 넣지 않는다.
# 대신 권한을 이 로그 그룹 하나로 좁혀 영향 범위를 제한한다.
resource "aws_iam_role" "cloudtrail_logs" {
  count       = var.enable_cloudtrail ? 1 : 0
  name        = "${var.name_prefix}-cloudtrail-logs"
  description = "CloudTrail delivery to CloudWatch Logs"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "cloudtrail.amazonaws.com" }
    }]
  })

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-cloudtrail-logs"
  })
}

resource "aws_iam_role_policy" "cloudtrail_logs" {
  count = var.enable_cloudtrail ? 1 : 0
  name  = "${var.name_prefix}-cloudtrail-logs"
  role  = aws_iam_role.cloudtrail_logs[0].id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid      = "WriteTrailEvents"
      Effect   = "Allow"
      Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
      Resource = ["${aws_cloudwatch_log_group.cloudtrail[0].arn}:log-stream:*"]
    }]
  })
}

resource "aws_cloudtrail" "management" {
  count = var.enable_cloudtrail ? 1 : 0
  name  = local.cloudtrail_name

  s3_bucket_name = aws_s3_bucket.logs.id
  s3_key_prefix  = local.cloudtrail_s3_key_prefix

  is_multi_region_trail         = true
  include_global_service_events = true
  enable_log_file_validation    = true

  cloud_watch_logs_group_arn = "${aws_cloudwatch_log_group.cloudtrail[0].arn}:*"
  cloud_watch_logs_role_arn  = aws_iam_role.cloudtrail_logs[0].arn

  # 관리 이벤트만 받는다. S3 객체·Lambda 호출 같은 데이터 이벤트는 양과 비용이 커서 넣지 않는다.
  event_selector {
    read_write_type           = "All"
    include_management_events = true
  }

  tags = merge(var.common_tags, {
    Name = local.cloudtrail_name
  })

  # 버킷 정책과 로그 쓰기 권한이 먼저 있어야 CreateTrail 검증을 통과한다.
  depends_on = [aws_s3_bucket_policy.logs, aws_iam_role_policy.cloudtrail_logs]
}
