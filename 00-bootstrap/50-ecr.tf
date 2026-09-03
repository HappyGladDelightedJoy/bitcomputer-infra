# 애플리케이션 이미지와 Helm Chart를 저장할 Private ECR Repository
locals {
  ecr_repositories = {
    "emr/charts/bitcomputer" = "IMMUTABLE"
    "emr/flask-radiology"    = "IMMUTABLE"
    "emr/frontend"           = "IMMUTABLE"
    "emr/llm-gateway"        = "IMMUTABLE"
    "emr/prescription"       = "IMMUTABLE"
    "emr/seed-data"          = "IMMUTABLE"
    "emr/spring-boot"        = "IMMUTABLE"
    "emr/validation-agent"   = "IMMUTABLE"
    "emr/xraygraph"          = "IMMUTABLE"
  }
}

resource "aws_ecr_repository" "this" {
  for_each = local.ecr_repositories

  name                 = each.key
  image_tag_mutability = each.value

  # 저장소에 이미지가 남아 있으면 Terraform Destroy가 실패하도록 보호
  force_delete = false

  encryption_configuration {
    encryption_type = "AES256"
  }

  tags = {
    Name = each.key
  }
}
