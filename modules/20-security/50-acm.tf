# CloudFront Viewer용 인증서 요청.
# DNS 검증 레코드 등록은 별도로 수행한다.
resource "aws_acm_certificate" "cloudfront" {
  count = var.domain_name != "" ? 1 : 0

  provider = aws.us_east_1

  domain_name       = var.domain_name
  validation_method = "DNS"

  lifecycle {
    create_before_destroy = true
  }

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-cloudfront-cert"
  })
}
