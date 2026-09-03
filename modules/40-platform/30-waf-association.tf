# WAF를 CloudFront에 붙이는 방식은 스코프에 따라 다르다.
#
# REGIONAL 스코프(ALB·API Gateway 대상)는 aws_wafv2_web_acl_association
# 자원이 따로 필요하다. 반면 CLOUDFRONT 스코프는 배포 자체의 web_acl_id
# 인자로만 연결되고, 별도의 association 자원이 존재하지 않는다
# (aws_wafv2_web_acl_association 문서: "이 자원은 CLOUDFRONT 스코프의
# Web ACL에는 쓸 수 없다").
#
# 실제 연결은 20-cloudfront.tf의 aws_cloudfront_distribution.this.web_acl_id
# 에서 이뤄진다. 이 파일은 그 이유를 남겨 두는 용도로만 존재하며 별도
# 자원을 만들지 않는다.
