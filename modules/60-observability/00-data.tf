# 파이프라인이 꺼져 있으면 조회도 하지 않는다. prod plan 에 아무것도 더하지 않기 위해서다.
data "aws_caller_identity" "current" {
  count = var.enable_observability_pipeline ? 1 : 0
}

data "aws_partition" "current" {
  count = var.enable_observability_pipeline ? 1 : 0
}

data "aws_region" "current" {
  count = var.enable_observability_pipeline ? 1 : 0
}

locals {
  enabled    = var.enable_observability_pipeline
  account_id = one(data.aws_caller_identity.current[*].account_id)
  partition  = one(data.aws_partition.current[*].partition)

  # Metric Stream 은 같은 리전의 Firehose 로만 보낼 수 있고, CloudFront·WAF 지표는
  # us-east-1 에만 생긴다. 그래서 리전마다 한 벌씩 만든다. 키는 plan 시점에 고정돼야
  # 해서 리전 이름이 아니라 역할 이름으로 둔다.
  delivery_regions = local.enabled ? {
    primary = {
      region = one(data.aws_region.current[*].region)
      namespaces = [
        "AWS/RDS", "AWS/ElastiCache", "AWS/AmazonMQ", "AWS/EFS", "AWS/ApplicationELB",
        "AWS/EKS", "AWS/SQS", "AWS/Bedrock", "AWS/Firehose", "AWS/Logs", "EMR/Logs",
      ]
      # 서울은 RDS 지표가 늘 있다. 전달 기록이 끊겼다는 것 자체가 장애다.
      missing_data = "breaching"
    }
    us_east_1 = {
      region     = "us-east-1"
      namespaces = ["AWS/CloudFront", "AWS/WAFV2"]
      # CloudFront 는 edge 단계에서만 생긴다. 그 전에는 보낼 지표가 없다.
      missing_data = "notBreaching"
    }
  } : {}
}
