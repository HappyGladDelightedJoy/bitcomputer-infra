# 로그 원문은 CloudWatch Logs 에 두고 숫자만 만든다. 차원 없이 EMR/Logs 한 곳에 모아
# 서울 Metric Stream 이 Datadog 으로 보낸다. 값이 없는 구간은 비워 둔다(default_value 없음).
locals {
  log_metric_namespace = "EMR/Logs"

  # Datadog 통합 역할(10-datadog-integration.tf)의 세션 이름. 이 역할의 크롤러가
  # 매분 정찰성 AccessDenied(ecs:ListClusters 등 일부러 안 준 권한)를 내는데, 그게
  # cloudtrail-access-denied 경보를 계속 울려 다른 주체의 거부 급증을 가린다.
  datadog_integration_role_name = "${var.name_prefix}-datadog-integration"

  # 파운데이션 로그 그룹. 이름이 들어온 것만 만든다.
  foundation_log_metric_filters = {
    cloudtrail-access-denied = {
      log_group = var.log_group_names.cloudtrail
      metric    = "CloudTrailAccessDenied"
      # Datadog 통합 역할의 세션만 뺀다. sessionContext.sessionIssuer.userName 이 그
      # 역할 이름과 같으면 제외. 이 필드가 없는 이벤트(루트·IAM 사용자)는 그대로 센다 -
      # NOT EXISTS 가 없으면 필드 부재 이벤트도 != 조건에서 함께 빠져 새는 구멍이 된다.
      pattern = "{ ($.errorCode = \"*AccessDenied*\") && (($.userIdentity.sessionContext.sessionIssuer.userName NOT EXISTS) || ($.userIdentity.sessionContext.sessionIssuer.userName != \"${local.datadog_integration_role_name}\")) }"
    }
    cloudtrail-network-security-change = {
      log_group = var.log_group_names.cloudtrail
      metric    = "CloudTrailNetworkSecurityChange"
      pattern   = "{ ($.eventSource = \"ec2.amazonaws.com\") && (($.eventName = \"AuthorizeSecurityGroupIngress\") || ($.eventName = \"AuthorizeSecurityGroupEgress\") || ($.eventName = \"RevokeSecurityGroupIngress\") || ($.eventName = \"RevokeSecurityGroupEgress\") || ($.eventName = \"CreateSecurityGroup\") || ($.eventName = \"DeleteSecurityGroup\") || ($.eventName = \"ModifySecurityGroupRules\") || ($.eventName = \"CreateVpcEndpoint\") || ($.eventName = \"ModifyVpcEndpoint\") || ($.eventName = \"DeleteVpcEndpoints\")) }"
    }
    cloudtrail-iam-write = {
      log_group = var.log_group_names.cloudtrail
      metric    = "CloudTrailIamWrite"
      pattern   = "{ ($.eventSource = \"iam.amazonaws.com\") && ($.readOnly IS FALSE) }"
    }
    ssm-session-start = {
      log_group = var.log_group_names.cloudtrail
      metric    = "SsmSessionStart"
      pattern   = "{ ($.eventSource = \"ssm.amazonaws.com\") && ($.eventName = \"StartSession\") }"
    }
    vpc-flow-reject = {
      log_group = var.log_group_names.vpc_flow
      metric    = "VpcFlowReject"
      pattern   = "[version, account, eni, source, destination, srcport, destport, protocol, packets, bytes, windowstart, windowend, action = \"REJECT\", flowlogstatus]"
    }
    rds-error = {
      log_group = var.log_group_names.rds_error
      metric    = "RdsErrorLogErrors"
      pattern   = "\"[ERROR]\""
    }
    rds-slowquery = {
      log_group = var.log_group_names.rds_slowquery
      metric    = "RdsSlowQueries"
      pattern   = "\"# Query_time\""
    }
    mq-general-warn-error = {
      log_group = var.log_group_names.mq_general
      metric    = "MqGeneralWarnError"
      pattern   = "?\"[warning]\" ?\"[error]\""
    }
    redis-slowlog = {
      log_group = var.log_group_names.redis_slow
      metric    = "RedisSlowLogEntries"
      # slow-log 그룹의 모든 줄이 느린 명령 하나다.
      pattern = ""
    }
  }

  eks_cluster_log_group = one(data.aws_cloudwatch_log_group.eks_cluster[*].name)

  cluster_log_metric_filters = {
    eks-audit-forbidden = {
      log_group = local.eks_cluster_log_group
      metric    = "EksAuditForbidden"
      pattern   = "{ $.responseStatus.code = 403 }"
    }
    eks-secret-get = {
      log_group = local.eks_cluster_log_group
      metric    = "EksSecretGet"
      pattern   = "{ ($.objectRef.resource = \"secrets\") && ($.verb = \"get\") }"
    }
    eks-authenticator-failure = {
      log_group = local.eks_cluster_log_group
      metric    = "EksAuthenticatorFailure"
      pattern   = var.eks_authenticator_failure_pattern
    }
  }

  log_metric_filters = merge(
    { for key, filter in local.foundation_log_metric_filters : key => filter if local.enabled && filter.log_group != null },
    var.enable_cluster_log_filters ? local.cluster_log_metric_filters : {},
  )
}

# 클러스터 로그 그룹은 eksctl 이 만든다. 없으면 plan 에서 바로 멈추도록 먼저 조회한다.
data "aws_cloudwatch_log_group" "eks_cluster" {
  count = var.enable_cluster_log_filters ? 1 : 0
  name  = "/aws/eks/${var.cluster_name}/cluster"
}

resource "aws_cloudwatch_log_metric_filter" "this" {
  for_each = local.log_metric_filters

  name           = "${var.name_prefix}-${each.key}"
  log_group_name = each.value.log_group
  pattern        = each.value.pattern

  metric_transformation {
    name      = each.value.metric
    namespace = local.log_metric_namespace
    value     = "1"
    unit      = "Count"
  }
}
