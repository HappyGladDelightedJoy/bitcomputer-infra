# CloudFront에 붙일 WebACL
#
# scope CLOUDFRONT인 WebACL은 us-east-1에서만 만들 수 있다 (CloudFront의
# 컨트롤 플레인이 버지니아에 있어서다). ALB에는 붙이지 않는다 — 진입점이
# CloudFront 하나이므로 거기서 한 번만 막으면 충분하다.
resource "aws_wafv2_web_acl" "cloudfront" {
  count    = var.enable_cloudfront_waf ? 1 : 0
  provider = aws.us_east_1

  name        = "${var.name_prefix}-cloudfront"
  description = "Managed rule baseline for the CloudFront distribution"
  scope       = "CLOUDFRONT"

  # 기본은 허용. 아래 관리형 규칙에서 매칭되는 요청만 차단한다.
  default_action {
    allow {}
  }

  rule {
    name     = "AWSManagedRulesCommonRuleSet"
    priority = 0

    # 관리형 규칙 그룹 자체의 판정을 그대로 쓴다 (Block/Count를 override하지 않는다).
    override_action {
      none {}
    }

    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesCommonRuleSet"
        vendor_name = "AWS"
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "${var.name_prefix}-common-rule-set"
      sampled_requests_enabled   = true
    }
  }

  rule {
    name     = "AWSManagedRulesKnownBadInputsRuleSet"
    priority = 1

    override_action {
      none {}
    }

    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesKnownBadInputsRuleSet"
        vendor_name = "AWS"
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "${var.name_prefix}-known-bad-inputs"
      sampled_requests_enabled   = true
    }
  }

  visibility_config {
    cloudwatch_metrics_enabled = true
    metric_name                = "${var.name_prefix}-cloudfront"
    sampled_requests_enabled   = true
  }

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-cloudfront"
  })
}
