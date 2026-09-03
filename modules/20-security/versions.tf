terraform {
  required_version = ">= 1.16.0, < 2.0.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.24.0, < 7.0.0"

      # WAF(CLOUDFRONT 스코프)와 ACM 인증서는 us-east-1 에서만 만들 수 있다.
      # Root Module이 넘겨주는 us_east_1 alias provider를 이 모듈 안에서 쓰겠다는 선언.
      configuration_aliases = [aws.us_east_1]
    }
  }
}
