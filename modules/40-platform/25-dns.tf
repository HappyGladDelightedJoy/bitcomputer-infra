locals {
  # CloudFront가 꺼져 있으면 가리킬 배포가 없다. 이름 둘 중 하나라도 비면 레코드를 만들지 않는다.
  manage_dns = var.enable_cloudfront && var.dns_zone_name != "" && var.dns_record_name != ""
}

# CloudFront 도메인은 배포를 새로 만들 때마다 바뀐다. 이 레코드가 없으면 구축마다
# 사람이 콘솔에서 커스텀 도메인을 새 배포로 옮겨야 하고, 옮기기 전까지 커스텀 도메인은
# 사라진 배포를 가리킨다. 존은 이 계정에 있으므로 Terraform이 레코드까지 맡는다.
# 존 자체는 여러 환경이 함께 쓰는 자원이라 Terraform이 만들지 않고 조회만 한다.
data "aws_route53_zone" "this" {
  count = local.manage_dns ? 1 : 0

  name         = var.dns_zone_name
  private_zone = false
}

# 별칭(A) 대신 CNAME인 이유: 이전 구축에서 사람이 손으로 만든 같은 이름의 CNAME이
# 남아 있다. Route53은 같은 이름에 CNAME과 A를 함께 두지 못해 A로 바꾸면 첫 apply가
# 충돌로 죽는다. allow_overwrite로 그 레코드를 그대로 인수한다.
resource "aws_route53_record" "cloudfront" {
  count = local.manage_dns ? 1 : 0

  zone_id = data.aws_route53_zone.this[0].zone_id
  name    = var.dns_record_name
  type    = "CNAME"
  ttl     = var.dns_record_ttl
  records = [aws_cloudfront_distribution.this[0].domain_name]

  allow_overwrite = true

  lifecycle {
    precondition {
      condition     = endswith(var.dns_record_name, ".${var.dns_zone_name}")
      error_message = "dns_record_name은 dns_zone_name 안의 이름이어야 한다."
    }
  }
}
