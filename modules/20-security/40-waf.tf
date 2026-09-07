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

    # 그룹 전체를 Count로 내리지 않는다. 아래 SizeRestrictions_BODY 한 규칙만 뺀다.
    override_action {
      none {}
    }

    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesCommonRuleSet"
        vendor_name = "AWS"

        # SizeRestrictions_BODY는 본문이 8KB를 넘으면 차단한다. X-ray 업로드
        # (multipart, 실측 24KB~46KB)가 여기 걸려 /api/radiology/upload-and-analyze
        # 가 CloudFront 403으로 떨어졌다(2026-09-07). 관리형 그룹은 규칙 하나에만
        # scope-down을 걸 수 없으므로 이 규칙을 Count로 내린다 - 매칭은 로그와
        # 지표에 남고 차단만 하지 않는다.
        #
        # 본문 크기의 실제 방어선은 애플리케이션이다. Spring의 multipart 기본값
        # (파일 1MB · 요청 10MB)이 상한이고, 그 위는 ALB의 요청 본문 한도다.
        # WAF는 어차피 CloudFront에서 16KB까지만 검사하므로 이 규칙을 켜 두어도
        # 큰 본문의 내용을 볼 수는 없다.
        rule_action_override {
          name = "SizeRestrictions_BODY"
          action_to_use {
            count {}
          }
        }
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
