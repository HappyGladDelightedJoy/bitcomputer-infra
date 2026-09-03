# 애플리케이션 이미지와 Helm Chart를 저장할 Private ECR Repository
locals {
  ecr_repositories = {
    "emr/charts/bitcomputer" = "IMMUTABLE"
    "emr/flask-radiology"    = "IMMUTABLE"
    "emr/frontend"           = "IMMUTABLE"
    "emr/llm-gateway"        = "IMMUTABLE"
    "emr/prescription"       = "IMMUTABLE"
    # 실제 계정에는 emr/seed-data가 아니라 emr/seeder로 만들어져 있다.
    # 코드를 실제 이름에 맞춘다 (README의 import 절차를 먼저 따른다).
    "emr/seeder"           = "IMMUTABLE"
    "emr/spring-boot"      = "IMMUTABLE"
    "emr/validation-agent" = "IMMUTABLE"
    "emr/xraygraph"        = "IMMUTABLE"

    # 아래 두 저장소는 콘솔에서 먼저 만들어졌다. Terraform이 관리하게 하려면
    # apply 전에 README의 import 명령을 실행해야 한다.
    "emr/mirror/arangodb"                     = "IMMUTABLE"
    "emr/mirror/aws-load-balancer-controller" = "IMMUTABLE"

    # Karpenter·미러링 대상. 이미지·차트 태그는 업스트림 버전 그대로 쓰므로
    # 같은 태그를 다시 push할 일이 없다 — 전부 IMMUTABLE로 잠근다.
    "emr/mirror/karpenter/controller" = "IMMUTABLE"
    "emr/mirror/karpenter/karpenter"  = "IMMUTABLE"
    "emr/mirror/metrics-server"       = "IMMUTABLE"
    "emr/mirror/external-secrets"     = "IMMUTABLE"
    "emr/mirror/argocd"               = "IMMUTABLE"
    "emr/mirror/redis"                = "IMMUTABLE"
    "emr/mirror/aws-cli"              = "IMMUTABLE"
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
