# Spot 회수·재조정·인스턴스 상태 변경 이벤트를 EventBridge로 받아 Karpenter
# 컨트롤러가 폴링하는 큐.
#
# 큐 이름을 클러스터 이름과 똑같이 둔다 - Karpenter 헬름 차트의
# `settings.interruptionQueue` 관례이자, 여러 클러스터가 있어도 큐 이름만
# 보고 어느 클러스터 것인지 알 수 있게 하기 위해서다.
resource "aws_sqs_queue" "karpenter_interruption" {
  count = var.enable_karpenter ? 1 : 0

  name                      = var.cluster_name
  message_retention_seconds = 300
  sqs_managed_sse_enabled   = true

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-karpenter-interruption"
  })
}

# EventBridge와 컨트롤러(20-controller-role.tf에서 sqs:*Message를 허용) 둘 다
# 이 큐에 메시지를 넣어야 한다.
data "aws_iam_policy_document" "karpenter_interruption_queue" {
  count = var.enable_karpenter ? 1 : 0

  statement {
    sid    = "AllowEventBridgeAndSqsSendMessage"
    effect = "Allow"

    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com", "sqs.amazonaws.com"]
    }

    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.karpenter_interruption[0].arn]
  }
}

resource "aws_sqs_queue_policy" "karpenter_interruption" {
  count = var.enable_karpenter ? 1 : 0

  queue_url = aws_sqs_queue.karpenter_interruption[0].id
  policy    = data.aws_iam_policy_document.karpenter_interruption_queue[0].json
}

locals {
  # Karpenter 공식 문서가 지정하는 4가지 이벤트 패턴 그대로.
  # aws.health는 예정된 유지보수(Scheduled Change), 나머지 셋은 EC2 자체
  # 이벤트다.
  karpenter_interruption_rules = var.enable_karpenter ? {
    health_event = {
      source      = ["aws.health"]
      detail_type = ["AWS Health Event"]
    }
    spot_interruption = {
      source      = ["aws.ec2"]
      detail_type = ["EC2 Spot Instance Interruption Warning"]
    }
    rebalance_recommendation = {
      source      = ["aws.ec2"]
      detail_type = ["EC2 Instance Rebalance Recommendation"]
    }
    instance_state_change = {
      source      = ["aws.ec2"]
      detail_type = ["EC2 Instance State-change Notification"]
    }
  } : {}
}

resource "aws_cloudwatch_event_rule" "karpenter_interruption" {
  for_each = local.karpenter_interruption_rules

  name = "${var.name_prefix}-karpenter-${replace(each.key, "_", "-")}"

  event_pattern = jsonencode({
    source      = each.value.source
    detail-type = each.value.detail_type
  })

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-karpenter-${replace(each.key, "_", "-")}"
  })
}

resource "aws_cloudwatch_event_target" "karpenter_interruption" {
  for_each = local.karpenter_interruption_rules

  rule      = aws_cloudwatch_event_rule.karpenter_interruption[each.key].name
  target_id = "karpenter-interruption-queue"
  arn       = aws_sqs_queue.karpenter_interruption[0].arn
}
