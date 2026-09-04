# Argo CD capability 역할이 클러스터 안에서 무엇을 할 수 있는지.
#
# access entry 는 `eksctl create capability` 가 만든다(테라폼 밖). 다만 AWS 는
# 거기에 **Kubernetes 권한을 하나도 붙이지 않는다** - 그래서 capability 가
# 떠 있어도 Application 이 아무것도 배포하지 못한다. 여기서 정책을 붙인다.
#
# 정책은 AmazonEKSClusterAdminPolicy 다. 이 클러스터에서 Argo CD 는 CRD
# (Gateway API · external-secrets · Karpenter), 네임스페이스, ClusterSecretStore
# 같은 클러스터 스코프 자원까지 만들어야 하므로 네임스페이스 스코프 Edit 로는
# 부족하다. AWS 문서는 prod 에 최소 권한(클러스터 read + 네임스페이스 write)을
# 권하지만, 그러려면 CRD 설치를 Argo CD 밖으로 빼야 한다 - 이번 범위 밖이다.
#
# enable_cluster_access 로 게이팅한다. capability 가 ACTIVE 가 되기 전에는
# access entry 가 없어 association 이 실패한다.

data "aws_caller_identity" "current" {}

data "aws_region" "current" {}

resource "aws_eks_access_policy_association" "argocd_capability" {
  count = var.enable_cluster_access ? 1 : 0

  cluster_name  = var.cluster_name
  principal_arn = aws_iam_role.argocd_capability.arn
  policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"

  access_scope {
    type = "cluster"
  }
}
