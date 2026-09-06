data "aws_eks_cluster" "bastion" {
  count = var.enable_bastion_cluster_access ? 1 : 0

  name = var.eks_cluster_name
}

resource "aws_vpc_security_group_ingress_rule" "eks_api_from_bastion" {
  count = var.enable_bastion_cluster_access ? 1 : 0

  security_group_id = (
    data.aws_eks_cluster.bastion[0].vpc_config[0].cluster_security_group_id
  )

  referenced_security_group_id = aws_security_group.bastion.id
  description                  = "HTTPS to EKS API from Bastion"
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-eks-api-from-bastion"
  })
}

# Bastion IAM Role을 EKS 인증 대상으로 등록
resource "aws_eks_access_entry" "bastion" {
  count = var.enable_bastion_cluster_access ? 1 : 0

  cluster_name  = data.aws_eks_cluster.bastion[0].name
  principal_arn = aws_iam_role.bastion.arn
  type          = "STANDARD"

  tags = var.common_tags
}

# 모든 Namespace의 워크로드 조회 권한을 부여
resource "aws_eks_access_policy_association" "bastion_view" {
  count = var.enable_bastion_cluster_access ? 1 : 0

  cluster_name  = aws_eks_access_entry.bastion[0].cluster_name
  principal_arn = aws_eks_access_entry.bastion[0].principal_arn
  policy_arn    = "arn:${data.aws_partition.current.partition}:eks::aws:cluster-access-policy/AmazonEKSViewPolicy"

  access_scope {
    type = "cluster"
  }
}
