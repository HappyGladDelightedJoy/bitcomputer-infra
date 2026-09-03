# 애플리케이션 이미지와 Helm Chart를 저장할 Private ECR Repository
locals {
  ecr_repositories = {
    "emr/charts/bitcomputer" = "IMMUTABLE"
    "emr/flask-radiology"    = "IMMUTABLE"
    "emr/frontend"           = "IMMUTABLE"
    "emr/llm-gateway"        = "IMMUTABLE"
    "emr/prescription"       = "IMMUTABLE"
    # 시더 이미지. 앱 레포 CI 가 미는 이름이 emr/seeder 다(emr/seed-data 는 오기).
    "emr/seeder"           = "IMMUTABLE"
    "emr/spring-boot"      = "IMMUTABLE"
    "emr/validation-agent" = "IMMUTABLE"
    "emr/xraygraph"        = "IMMUTABLE"

    # 서드파티 미러. PoC 때 콘솔로 만들었던 것은 2026-09-03 에 지웠다 - 이제
    # 이 층이 처음부터 만든다(README "이 층이 계정의 유일한 소유자다").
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
