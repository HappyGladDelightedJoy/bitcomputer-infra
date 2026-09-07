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

# Bastion 은 gitops bootstrap/*(cluster secret · AppProject · root Application)을
# kubectl apply 하는 유일한 경로다. View 로는 안 되고 ClusterAdmin 이 필요하다
# (decision.md "Bastion 역할에 EKS access entry (ClusterAdmin)").
moved {
  from = aws_eks_access_policy_association.bastion_view
  to   = aws_eks_access_policy_association.bastion_admin
}

resource "aws_eks_access_policy_association" "bastion_admin" {
  count = var.enable_bastion_cluster_access ? 1 : 0

  cluster_name  = aws_eks_access_entry.bastion[0].cluster_name
  principal_arn = aws_eks_access_entry.bastion[0].principal_arn
  policy_arn    = "arn:${data.aws_partition.current.partition}:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"

  access_scope {
    type = "cluster"
  }
}
