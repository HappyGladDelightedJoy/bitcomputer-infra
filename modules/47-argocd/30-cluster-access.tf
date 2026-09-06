# Capability 생성 시 AWS가 만든 Access Entry에 배포 권한을 추가한다.
# Capability의 기본 동작 권한과 애플리케이션 배포 권한은 구분한다.
#
# ClusterAdmin은 클러스터 전체 관리 권한이다.
# CRD와 ClusterRole 등 클러스터 범위 리소스를 배포하는 구성에 사용한다.
# Capability 생성 전에는 enable_cluster_access = false를 유지한다.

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
