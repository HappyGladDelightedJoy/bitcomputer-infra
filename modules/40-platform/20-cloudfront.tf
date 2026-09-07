# aws_cloudfront_distribution의 origin.domain_name은 VPC Origin을 쓸 때도
# Provider 스키마상 필수다(실제 라우팅은 vpc_origin_id가 하지만 필드 자체는
# 비워둘 수 없다). alb_arn만 받으므로 ALB의 DNS 이름을 조회해 채운다.
data "aws_lb" "this" {
  count = var.enable_cloudfront ? 1 : 0

  arn = var.alb_arn

  lifecycle {
    postcondition {
      condition     = self.internal && self.load_balancer_type == "application"
      error_message = "CloudFront VPC Origin에는 Internal Application Load Balancer를 전달해야 한다."
    }
  }
}

# ALB가 Private Subnet에만 있어 CloudFront가 직접 붙을 수 없다.
# VPC Origin이 CloudFront 엣지에서 VPC 내부로 들어오는 전용 경로를 만든다 -
# ALB를 인터넷에 노출하지 않고도 CloudFront가 오리진으로 쓸 수 있게 한다.
resource "aws_cloudfront_vpc_origin" "alb" {
  count = var.enable_cloudfront ? 1 : 0

  vpc_origin_endpoint_config {
    name       = "${var.name_prefix}-alb"
    arn        = var.alb_arn
    http_port  = 80
    https_port = 443
    # ALB 쪽은 Gateway API 컨트롤러가 만드는 리스너가 HTTP다 - TLS 종료는
    # CloudFront 엣지에서 끝내고, VPC 안쪽(엣지→ALB)은 평문으로 둔다.
    origin_protocol_policy = "http-only"

    origin_ssl_protocols {
      items    = ["TLSv1.2"]
      quantity = 1
    }
  }

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-alb-vpc-origin"
  })

  depends_on = [
    aws_vpc_security_group_ingress_rule.alb_from_cloudfront
  ]
}

resource "aws_cloudfront_distribution" "this" {
  count = var.enable_cloudfront ? 1 : 0

  enabled = true

  # us-east-1 글로벌 엣지 중 한국 사용자가 주로 물리는 리전만 포함해 비용을
  # 아낀다. 북미·유럽·아시아 주요 리전이 PriceClass_200에 들어간다.
  price_class = "PriceClass_200"

  # CLOUDFRONT 스코프 WAF는 별도 association 자원이 없다 - web_acl_id로만
  # 붙인다. 자세한 설명은 30-waf-association.tf.
  web_acl_id = var.waf_web_acl_arn

  origin {
    origin_id   = "alb"
    domain_name = data.aws_lb.this[0].dns_name

    vpc_origin_config {
      vpc_origin_id = aws_cloudfront_vpc_origin.alb[0].id
    }
  }

  default_cache_behavior {
    target_origin_id       = "alb"
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD", "OPTIONS", "PUT", "PATCH", "POST", "DELETE"]
    cached_methods         = ["GET", "HEAD"]

    # 관리형 정책 CachingDisabled. 오리진이 API·인증 기반 앱이라 CloudFront가
    # 캐시하면 사용자마다 다른 응답이 섞인다 - 정적 자산 캐시가 필요해지면
    # 그때 별도 behavior를 추가한다.
    # https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/using-managed-cache-policies.html
    cache_policy_id = "4135ea2d-6df8-44a3-9df3-4b5a84be39ad"

    # 관리형 정책 AllViewer. 쿠키·헤더·쿼리스트링을 전부 오리진에 전달한다 -
    # 인증이 쿠키 기반이라 하나라도 빠지면 로그인 세션이 끊긴다.
    origin_request_policy_id = "216adef6-5c7f-47e4-b989-5492eafa07d3"
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  # ACM 인증서가 있으면(도메인을 붙이는 경우) 그 인증서를 쓰고, 없으면
  # CloudFront 기본 인증서(*.cloudfront.net)로 뜬다. 정확히 하나만
  # 필요하므로 상호 배타적인 두 dynamic 블록으로 나눈다.
  dynamic "viewer_certificate" {
    for_each = var.acm_certificate_arn != null ? [var.acm_certificate_arn] : []

    content {
      acm_certificate_arn      = viewer_certificate.value
      ssl_support_method       = "sni-only"
      minimum_protocol_version = "TLSv1.2_2021"
    }
  }

  dynamic "viewer_certificate" {
    for_each = var.acm_certificate_arn == null ? [1] : []

    content {
      cloudfront_default_certificate = true
    }
  }

  # 커스텀 인증서와 도메인이 둘 다 있을 때만 별칭을 등록한다. 인증서 없이
  # 별칭만 넣으면 apply가 실패한다.
  aliases = var.acm_certificate_arn != null && var.domain_name != "" ? [var.domain_name] : []

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-cloudfront"
  })
}
