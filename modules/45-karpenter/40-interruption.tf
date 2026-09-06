# Karpenter가 EC2 중단 및 상태 변경 이벤트를 수신할 SQS Queue
resource "aws_sqs_queue" "karpenter_interruption" {
  count = var.enable_karpenter ? 1 : 0

  name                      = var.cluster_name
  message_retention_seconds = 300
  sqs_managed_sse_enabled   = true

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-karpenter-interruption"
  })
}

data "aws_iam_policy_document" "karpenter_interruption_queue" {
  count = var.enable_karpenter ? 1 : 0

  statement {
    sid     = "AllowEventServicesSendMessage"
    effect  = "Allow"
    actions = ["sqs:SendMessage"]
    resources = [
      aws_sqs_queue.karpenter_interruption[0].arn
    ]

    principals {
      type = "Service"
      identifiers = [
        "events.amazonaws.com",
        "sqs.amazonaws.com",
      ]
    }
  }

  # 암호화되지 않은 HTTP 연결을 명시적으로 거부
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["sqs:*"]
    resources = [aws_sqs_queue.karpenter_interruption[0].arn]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_sqs_queue_policy" "karpenter_interruption" {
  count = var.enable_karpenter ? 1 : 0

  queue_url = aws_sqs_queue.karpenter_interruption[0].id
  policy    = data.aws_iam_policy_document.karpenter_interruption_queue[0].json
}

locals {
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
    capacity_reservation_interruption = {
      source      = ["aws.ec2"]
      detail_type = ["EC2 Capacity Reservation Instance Interruption Warning"]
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

  depends_on = [
    aws_sqs_queue_policy.karpenter_interruption
  ]
}
