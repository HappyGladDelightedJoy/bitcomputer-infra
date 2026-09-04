# Karpenter Controller의 EC2 Node 밒 Launch Template 생명주기 권한
data "aws_iam_policy_document" "karpenter_controller_node_lifecycle" {
  count = var.enable_karpenter ? 1 : 0

  statement {
    sid    = "AllowScopedEC2InstanceAccessActions"
    effect = "Allow"
    actions = [
      "ec2:RunInstances",
      "ec2:CreateFleet",
    ]
    resources = [
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}::image/*",
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}::snapshot/*",
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}:*:security-group/*",
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}:*:subnet/*",
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}:*:capacity-reservation/*",
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}:*:placement-group/*",
    ]
  }

  statement {
    sid    = "AllowScopedEC2LaunchTemplateAccessActions"
    effect = "Allow"
    actions = [
      "ec2:RunInstances",
      "ec2:CreateFleet",
    ]
    resources = [
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}:*:launch-template/*",
    ]

    condition {
      test     = "StringEquals"
      variable = "aws:ResourceTag/kubernetes.io/cluster/${var.cluster_name}"
      values   = ["owned"]
    }

    condition {
      test     = "StringLike"
      variable = "aws:ResourceTag/karpenter.sh/nodepool"
      values   = ["*"]
    }
  }

  statement {
    sid    = "AllowScopedEC2InstanceActionsWithTags"
    effect = "Allow"
    actions = [
      "ec2:RunInstances",
      "ec2:CreateFleet",
      "ec2:CreateLaunchTemplate",
    ]
    resources = [
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}:*:fleet/*",
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}:*:instance/*",
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}:*:volume/*",
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}:*:network-interface/*",
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}:*:launch-template/*",
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}:*:spot-instances-request/*",
    ]

    condition {
      test     = "StringEquals"
      variable = "aws:RequestTag/kubernetes.io/cluster/${var.cluster_name}"
      values   = ["owned"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:RequestTag/eks:eks-cluster-name"
      values   = [var.cluster_name]
    }

    condition {
      test     = "StringLike"
      variable = "aws:RequestTag/karpenter.sh/nodepool"
      values   = ["*"]
    }
  }

  statement {
    sid     = "AllowScopedResourceCreationTagging"
    effect  = "Allow"
    actions = ["ec2:CreateTags"]
    resources = [
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}:*:fleet/*",
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}:*:instance/*",
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}:*:volume/*",
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}:*:network-interface/*",
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}:*:launch-template/*",
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}:*:spot-instances-request/*",
    ]

    condition {
      test     = "StringEquals"
      variable = "aws:RequestTag/kubernetes.io/cluster/${var.cluster_name}"
      values   = ["owned"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:RequestTag/eks:eks-cluster-name"
      values   = [var.cluster_name]
    }

    condition {
      test     = "StringEquals"
      variable = "ec2:CreateAction"
      values = [
        "RunInstances",
        "CreateFleet",
        "CreateLaunchTemplate",
      ]
    }

    condition {
      test     = "StringLike"
      variable = "aws:RequestTag/karpenter.sh/nodepool"
      values   = ["*"]
    }
  }

  statement {
    sid     = "AllowScopedResourceTagging"
    effect  = "Allow"
    actions = ["ec2:CreateTags"]
    resources = [
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}:*:instance/*",
    ]

    condition {
      test     = "StringEquals"
      variable = "aws:ResourceTag/kubernetes.io/cluster/${var.cluster_name}"
      values   = ["owned"]
    }

    condition {
      test     = "StringLike"
      variable = "aws:ResourceTag/karpenter.sh/nodepool"
      values   = ["*"]
    }

    condition {
      test     = "StringEqualsIfExists"
      variable = "aws:RequestTag/eks:eks-cluster-name"
      values   = [var.cluster_name]
    }

    condition {
      test     = "ForAllValues:StringEquals"
      variable = "aws:TagKeys"
      values = [
        "eks:eks-cluster-name",
        "karpenter.sh/nodeclaim",
        "Name",
      ]
    }
  }

  statement {
    sid    = "AllowScopedDeletion"
    effect = "Allow"
    actions = [
      "ec2:TerminateInstances",
      "ec2:DeleteLaunchTemplate",
    ]
    resources = [
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}:*:instance/*",
      "arn:${data.aws_partition.current[0].partition}:ec2:${data.aws_region.current[0].region}:*:launch-template/*",
    ]

    condition {
      test     = "StringEquals"
      variable = "aws:ResourceTag/kubernetes.io/cluster/${var.cluster_name}"
      values   = ["owned"]
    }

    condition {
      test     = "StringLike"
      variable = "aws:ResourceTag/karpenter.sh/nodepool"
      values   = ["*"]
    }
  }

  # EC2NodeClass에서 지정한 사전 생성 Node Role만 EC2에 전달
  statement {
    sid       = "AllowPassingInstanceRole"
    effect    = "Allow"
    actions   = ["iam:PassRole"]
    resources = [aws_iam_role.karpenter_node[0].arn]

    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy" "karpenter_controller_node_lifecycle" {
  count = var.enable_karpenter ? 1 : 0

  name   = "${var.name_prefix}-karpenter-node-lifecycle"
  role   = aws_iam_role.karpenter_controller[0].id
  policy = data.aws_iam_policy_document.karpenter_controller_node_lifecycle[0].json
}
