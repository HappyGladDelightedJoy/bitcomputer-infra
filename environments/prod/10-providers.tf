terraform {
  # 6.24.0 이 하한이다. Regional NAT Gateway 의 `availability_mode = "regional"`
  # 이 그 버전부터 들어왔다 — 낮추면 NAT 가 조용히 존별(zonal)로 만들어진다.
  required_version = ">= 1.10.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.24.0, < 7.0.0"
    }
  }
}

provider "aws" {
  region = var.region

  # 모든 자원에 붙는다. 개별 자원에서 tags 를 다시 쓰면 병합된다.
  default_tags {
    tags = local.common_tags
  }
}

# CloudFront · WAF · ACM 전용.
#
# **셋 다 us-east-1 에서만 만들 수 있다.** CloudFront 는 글로벌 서비스라
# 그 컨트롤 플레인이 버지니아에 있고, 거기에 붙일 WAF(스코프 CLOUDFRONT)와
# 인증서도 같은 리전이어야 한다. ALB 에 붙일 인증서는 반대로 ap-northeast-2 여야
# 하므로, 나중에 인증서를 둘 만들게 되면 리전이 갈린다.
provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1"

  default_tags {
    tags = local.common_tags
  }
}
