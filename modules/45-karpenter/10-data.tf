# Karpenter Controller IRSA와 권한 정책에 필요한 현재 AWS 정보를 조회
# EKS는 eksctl이 생성하므로 Terraform에서는 기존 Cluster와 OIDC Provider를 읽기만 한다.

# Cluster 생성 전에는 조회 자체가 실패하므로 모든 Data Source를 enable_karpenter 값으로 조건부 활성화

data "aws_partition" "current" {
  count = var.enable_karpenter ? 1 : 0
}

data "aws_region" "current" {
  count = var.enable_karpenter ? 1 : 0
}

data "aws_eks_cluster" "this" {
  count = var.enable_karpenter ? 1 : 0

  name = var.cluster_name
}

# eksctl cluster 설정의 iam.withOIDC: true가 생성한 Provider를 조회
data "aws_iam_openid_connect_provider" "this" {
  count = var.enable_karpenter ? 1 : 0

  url = data.aws_eks_cluster.this[0].identity[0].oidc[0].issuer
}
