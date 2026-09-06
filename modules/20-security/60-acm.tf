# CloudFront용 ACM 인증서
#
# domain_name이 비어 있으면 만들지 않는다. CloudFront의 기본 도메인
# (*.cloudfront.net)만으로 시작하고, 커스텀 도메인이 정해지면 그때 값을 넣는다.
resource "aws_acm_certificate" "cloudfront" {
  count = var.domain_name != "" ? 1 : 0

  # ACM 인증서도 CloudFront와 같은 us-east-1이어야 붙일 수 있다.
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

# 이 계정이 도메인의 Route53 Zone을 갖고 있다는 보장이 없어 검증 레코드를
# 자동 생성하지 않는다. acm_validation_records 출력을 보고 실제 DNS
# provider(외부 등록기관 포함)에 손으로 CNAME을 등록한다.
