# karpenter Namespace의 karpenter ServiceAccount만 Assume할 수 있는 IRSA Role
data "aws_iam_policy_document" "karpenter_controller_assume" {
  count = var.enable_karpenter ? 1 : 0

  statement {
    sid     = "KarpenterControllerIRSA"
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type = "Federated"
      identifiers = [
        data.aws_iam_openid_connect_provider.this[0].arn
      ]
    }

    condition {
      test = "StringEquals"
      variable = "${replace(
        data.aws_iam_openid_connect_provider.this[0].url,
        "https://",
        ""
      )}:sub"
      values = ["system:serviceaccount:karpenter:karpenter"]
    }

    condition {
      test = "StringEquals"
      variable = "${replace(
        data.aws_iam_openid_connect_provider.this[0].url,
        "https://",
        ""
      )}:aud"
      values = ["sts.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "karpenter_controller" {
  count = var.enable_karpenter ? 1 : 0

  name               = "${var.name_prefix}-karpenter-controller"
  description        = "IRSA role for the Karpenter Controller"
  assume_role_policy = data.aws_iam_policy_document.karpenter_controller_assume[0].json

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-karpenter-controller"
  })
}
