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

    # Karpenter·ESO 미러. ArgoCD 는 EKS Capability(관리형)라 이미지가 클러스터에
    # 없다 - argocd·redis·aws-cli 미러는 만들지 않는다. metrics-server 는 eksctl 이
    # EKS 관리형 애드온으로 설치하므로(2026-09-07) 미러하지 않는다.
    # Karpenter·미러링 대상. 이미지·차트 태그는 업스트림 버전 그대로 쓰므로
    # 같은 태그를 다시 push할 일이 없다 — 전부 IMMUTABLE로 잠근다.
    "emr/mirror/karpenter/controller" = "IMMUTABLE"
    "emr/mirror/karpenter/karpenter"  = "IMMUTABLE"
    "emr/mirror/external-secrets"     = "IMMUTABLE"

    # OpenTelemetry Collector 미러. 이미지는 contrib 배포판, 차트는 공식
    # opentelemetry-collector 다. 차트 저장소 이름은 helm push 가 차트 이름으로
    # 정하므로(emr/mirror/<차트명>) 바꾸지 않는다. 이미지 태그와 차트 버전은
    # 번호가 달라 저장소를 나눈다.
    "emr/mirror/otel-collector-contrib"  = "IMMUTABLE"
    "emr/mirror/opentelemetry-collector" = "IMMUTABLE"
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
