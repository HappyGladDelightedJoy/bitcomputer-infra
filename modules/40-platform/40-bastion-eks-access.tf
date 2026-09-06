# Bastion 이 kubectl 로 클러스터에 붙을 수 있게 하는 EKS access entry.
#
# 클러스터 엔드포인트가 private 뿐이라 kubectl 은 Bastion 에서만 돈다. 그런데
# Bastion 역할의 IAM 권한(eks:DescribeCluster)은 update-kubeconfig 까지만이고,
# Kubernetes 안에서 무엇을 할 수 있는지는 access entry 가 정한다. 이게 없으면
# `kubectl apply bootstrap/*` 이 Unauthorized 로 끝난다.
#
# 클러스터가 있어야 만들 수 있으므로 enable_bastion_cluster_access 로 게이팅
# (45-karpenter 의 enable_karpenter 와 같은 apply 에서 켠다).
#
# ClusterAdmin 인 이유: Bastion 은 부트스트랩·장애 대응 자리다. 최소 권한으로
# 좁히려면 Bastion 을 쓰는 사람마다 별도 IAM 주체를 두는 편이 맞다 - 이번 범위 밖.

# EKS access entry는 인증/권한만 부여한다. private API까지 TCP가 도달하려면
# Bastion egress와 별개로 EKS cluster SG에도 Bastion SG의 443 ingress가 필요하다.
# EKS는 eksctl이 생성하므로 첫 foundation apply에서는 조회하지 않는다.
data "aws_eks_cluster" "bastion" {
  count = var.enable_bastion_cluster_access ? 1 : 0

  name = var.cluster_name
}

resource "aws_vpc_security_group_ingress_rule" "bastion_to_cluster_api" {
  count = var.enable_bastion_cluster_access ? 1 : 0

  security_group_id            = data.aws_eks_cluster.bastion[0].vpc_config[0].cluster_security_group_id
  referenced_security_group_id = var.bastion_security_group_id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
  description                  = "Private Kubernetes API access from the SSM Bastion"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-bastion-to-cluster-api"
  })
}

resource "aws_eks_access_entry" "bastion" {
  count = var.enable_bastion_cluster_access ? 1 : 0

  cluster_name  = var.cluster_name
  principal_arn = var.bastion_role_arn
  type          = "STANDARD"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-bastion"
  })
}

resource "aws_eks_access_policy_association" "bastion" {
  count = var.enable_bastion_cluster_access ? 1 : 0

  cluster_name  = var.cluster_name
  principal_arn = var.bastion_role_arn
  policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"

  access_scope {
    type = "cluster"
  }

  depends_on = [aws_eks_access_entry.bastion]
}
