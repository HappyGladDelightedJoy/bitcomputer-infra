# CLOUDFRONT WebACL의 로그 그룹은 us-east-1이며 이름은 aws-waf-logs-로 시작한다.
resource "aws_cloudwatch_log_group" "waf" {
  count             = var.enable_cloudfront_waf && var.enable_waf_logging ? 1 : 0
  provider          = aws.us_east_1
  name              = "aws-waf-logs-${var.name_prefix}"
  retention_in_days = var.waf_log_retention_days
  tags              = var.common_tags
}

resource "aws_wafv2_web_acl_logging_configuration" "cloudfront" {
  count                   = var.enable_cloudfront_waf && var.enable_waf_logging ? 1 : 0
  provider                = aws.us_east_1
  resource_arn            = aws_wafv2_web_acl.cloudfront[0].arn
  log_destination_configs = [aws_cloudwatch_log_group.waf[0].arn]
  redacted_fields {
    single_header { name = "authorization" }
  }
  redacted_fields {
    single_header { name = "cookie" }
  }
  redacted_fields {
    query_string {}
  }
}
