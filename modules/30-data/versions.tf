terraform {
  required_version = ">= 1.16.0, < 2.0.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.24.0, < 7.0.0"
    }

    # AmazonMQ 비밀번호를 코드에 평문으로 두지 않기 위해 random_password로 생성한다.
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}
