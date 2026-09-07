# CloudFront v2 로그 API는 us-east-1을 사용하고 S3 목적지는 서비스 리전이어도 된다.
# 30-data가 버킷 정책을 만든 후 전달하는 ARN을 사용한다. legacy ACL은 사용하지 않는다.
resource "aws_cloudwatch_log_delivery_source" "cloudfront" {
  count        = var.enable_cloudfront && var.enable_access_logs ? 1 : 0
  region       = "us-east-1"
  name         = "${var.name_prefix}-cloudfront"
  log_type     = "ACCESS_LOGS"
  resource_arn = aws_cloudfront_distribution.this[0].arn
  tags         = var.common_tags
}

resource "aws_cloudwatch_log_delivery_destination" "cloudfront" {
  count         = var.enable_cloudfront && var.enable_access_logs ? 1 : 0
  region        = "us-east-1"
  name          = "${var.name_prefix}-cloudfront"
  output_format = "json"
  delivery_destination_configuration {
    destination_resource_arn = var.logs_bucket_arn
  }
  tags = var.common_tags
}

resource "aws_cloudwatch_log_delivery" "cloudfront" {
  count                    = var.enable_cloudfront && var.enable_access_logs ? 1 : 0
  region                   = "us-east-1"
  delivery_source_name     = aws_cloudwatch_log_delivery_source.cloudfront[0].name
  delivery_destination_arn = aws_cloudwatch_log_delivery_destination.cloudfront[0].arn
  # 인증 쿠키와 query string은 수집하지 않는다.
  record_fields = ["date", "time", "c-ip", "cs-method", "cs-uri-stem", "sc-status", "time-taken", "x-edge-request-id"]
  tags          = var.common_tags
}
