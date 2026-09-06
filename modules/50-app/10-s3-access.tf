locals {
  s3_workloads = var.enable_app_s3_access ? var.workload_s3_access : {}
}

data "aws_eks_cluster" "this" {
  count = var.enable_app_s3_access ? 1 : 0
  name  = var.cluster_name
}

data "aws_iam_openid_connect_provider" "this" {
  count = var.enable_app_s3_access ? 1 : 0
  url   = data.aws_eks_cluster.this[0].identity[0].oidc[0].issuer
}

resource "aws_iam_role" "s3" {
  for_each = local.s3_workloads
  name     = "${var.name_prefix}-${each.key}-s3"
  tags     = var.common_tags
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = data.aws_iam_openid_connect_provider.this[0].arn }
      Condition = {
        StringEquals = {
          "${replace(data.aws_eks_cluster.this[0].identity[0].oidc[0].issuer, "https://", "")}:aud" = "sts.amazonaws.com"
          "${replace(data.aws_eks_cluster.this[0].identity[0].oidc[0].issuer, "https://", "")}:sub" = "system:serviceaccount:${each.value.namespace}:${each.value.service_account}"
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "s3" {
  for_each = local.s3_workloads
  name     = "xray-prefix-access"
  role     = aws_iam_role.s3[each.key].name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      [{
        Sid      = "ListConfiguredPrefixes"
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = var.xray_bucket_arn
        Condition = {
          StringLike = {
            "s3:prefix" = [for p in setunion(each.value.read_prefixes, each.value.write_prefixes) : "${p}*"]
          }
        }
      }],
      length(each.value.read_prefixes) == 0 ? [] : [{
        Sid      = "ReadConfiguredObjects"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:GetObjectVersion"]
        Resource = [for p in each.value.read_prefixes : "${var.xray_bucket_arn}/${p}*"]
      }],
      length(each.value.write_prefixes) == 0 ? [] : [{
        Sid      = "WriteConfiguredObjects"
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:AbortMultipartUpload", "s3:ListMultipartUploadParts"]
        Resource = [for p in each.value.write_prefixes : "${var.xray_bucket_arn}/${p}*"]
      }]
    )
  })
}
