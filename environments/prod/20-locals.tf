locals {
  # <project>-<environment>-<resource> 형식으로 이름을 만든다.
  #   emr-platform-prod-vpc / emr-platform-prod-alb / emr-platform-prod-efs
  name_prefix = "${var.project_name}-${var.environment}"

  common_tags = {
    Project     = var.project_name
    Environment = var.environment
    ManagedBy   = "Terraform"
    Team        = "AWS4"
  }

  # AZ 를 셋 쓰는 이유는 AmazonMQ 다.
  #
  # EKS 자체는 둘이면 되는데, RabbitMQ 클러스터 배포가 노드 3개를 서로 다른
  # AZ 3곳에 둔다. 여기를 둘로 줄이면 MQ 를 단일 인스턴스로 내려야 한다.
  azs = [for s in ["a", "b", "c"] : "${var.region}${s}"]
}
