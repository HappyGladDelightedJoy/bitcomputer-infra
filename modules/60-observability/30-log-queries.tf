# 경보를 받은 사람이 원문을 바로 여는 Logs Insights 저장 쿼리. 이름의 / 가 콘솔 폴더가 된다.
locals {
  foundation_log_queries = {
    rds-error = {
      log_group = var.log_group_names.rds_error
      query     = <<-EOT
        fields @timestamp, @message
        | filter @message like /\[ERROR\]/
        | sort @timestamp desc
        | limit 100
      EOT
    }
    mq-general-warn-error = {
      log_group = var.log_group_names.mq_general
      query     = <<-EOT
        fields @timestamp, @message
        | filter @message like /\[(warning|error)\]/
        | sort @timestamp desc
        | limit 100
      EOT
    }
    vpc-flow-reject = {
      log_group = var.log_group_names.vpc_flow
      query     = <<-EOT
        fields @timestamp, srcAddr, dstAddr, dstPort, protocol
        | filter action = "REJECT"
        | stats count(*) as rejects by srcAddr, dstAddr, dstPort, protocol
        | sort rejects desc
        | limit 50
      EOT
    }
    cloudtrail-access-denied = {
      log_group = var.log_group_names.cloudtrail
      query     = <<-EOT
        fields @timestamp, eventSource, eventName, errorCode, userIdentity.arn, sourceIPAddress
        | filter errorCode like /AccessDenied/
        | stats count(*) as denied by userIdentity.arn, eventSource, eventName
        | sort denied desc
        | limit 50
      EOT
    }
  }

  cluster_log_queries = {
    eks-audit-forbidden = {
      log_group = local.eks_cluster_log_group
      query     = <<-EOT
        fields @timestamp, user.username, verb, objectRef.resource, objectRef.namespace
        | filter responseStatus.code = 403
        | stats count(*) as forbidden by user.username, verb, objectRef.resource
        | sort forbidden desc
        | limit 50
      EOT
    }
  }

  log_queries = merge(
    { for key, query in local.foundation_log_queries : key => query if local.enabled && query.log_group != null },
    var.enable_cluster_log_filters ? local.cluster_log_queries : {},
  )
}

resource "aws_cloudwatch_query_definition" "this" {
  for_each = local.log_queries

  name            = "${var.name_prefix}/${each.key}"
  log_group_names = [each.value.log_group]
  query_string    = each.value.query
}
