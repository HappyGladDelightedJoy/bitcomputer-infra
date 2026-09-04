# Karpenter Controller가 Cluster와 AWS 리소스를 조회하고 Interruption Queue를 소비하는 데 필요한 권한
data "aws_iam_policy_document" "karpenter_controller_service_access" {
  count = var.enable_karpenter ? 1 : 0

  statement {
    sid       = "AllowAPIServerEndpointDiscovery"
    effect    = "Allow"
    actions   = ["eks:DescribeCluster"]
    resources = [data.aws_eks_cluster.this[0].arn]
  }

  statement {
    sid    = "AllowInterruptionQueueActions"
    effect = "Allow"
    actions = [
      "sqs:DeleteMessage",
      "sqs:GetQueueUrl",
      "sqs:ReceiveMessage",
    ]
    resources = [aws_sqs_queue.karpenter_interruption[0].arn]
  }

  statement {
    sid       = "AllowZonalShiftStatusReadOnly"
    effect    = "Allow"
    actions   = ["arc-zonal-shift:GetManagedResource"]
    resources = ["*"]

    condition {
      test     = "StringEquals"
      variable = "arc-zonal-shift:ResourceIdentifier"
      values   = [data.aws_eks_cluster.this[0].arn]
    }
  }

  statement {
    sid    = "AllowRegionalEC2ReadActions"
    effect = "Allow"
    actions = [
      "ec2:DescribeCapacityReservations",
      "ec2:DescribeImages",
      "ec2:DescribeInstances",
      "ec2:DescribeInstanceStatus",
      "ec2:DescribeInstanceTypeOfferings",
      "ec2:DescribeInstanceTypes",
      "ec2:DescribeLaunchTemplates",
      "ec2:DescribePlacementGroups",
      "ec2:DescribeSecurityGroups",
      "ec2:DescribeSpotPriceHistory",
      "ec2:DescribeSubnets",
    ]
    resources = ["*"]

    condition {
      test     = "StringEquals"
      variable = "aws:RequestedRegion"
      values   = [data.aws_region.current[0].region]
    }
  }

  # EC2NodeClass의 AL2023 AMI Alias를 AWS 공개 SSM Parameter에서 조회
  statement {
    sid     = "AllowPublicAMIParameterRead"
    effect  = "Allow"
    actions = ["ssm:GetParameter"]
    resources = [
      "arn:${data.aws_partition.current[0].partition}:ssm:${data.aws_region.current[0].region}::parameter/aws/service/*",
    ]
  }
}

resource "aws_iam_role_policy" "karpenter_controller_service_access" {
  count = var.enable_karpenter ? 1 : 0

  name   = "${var.name_prefix}-karpenter-service-access"
  role   = aws_iam_role.karpenter_controller[0].id
  policy = data.aws_iam_policy_document.karpenter_controller_service_access[0].json
}
