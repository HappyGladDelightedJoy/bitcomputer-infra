# Karpenter 컨트롤러 IRSA와 정책 조건에 필요한 데이터를 모은다.
#
# 전부 var.enable_karpenter로 게이팅한다. 클러스터가 아직 없는 1차 apply
# 단계에서 이 데이터 소스들이 평가되면 "존재하지 않는 클러스터/OIDC Provider를
# 조회"하다 실패한다.

data "aws_caller_identity" "current" {
  count = var.enable_karpenter ? 1 : 0
}

data "aws_partition" "current" {
  count = var.enable_karpenter ? 1 : 0
}

data "aws_region" "current" {
  count = var.enable_karpenter ? 1 : 0
}

# eksctl이 만든 클러스터를 이름으로 조회한다.
#
# 클러스터는 eksctl이 만들어 Terraform state 밖에 있다 - resource가 아니라
# data로 읽는다.
data "aws_eks_cluster" "this" {
  count = var.enable_karpenter ? 1 : 0

  name = var.cluster_name
}

# 컨트롤러 IRSA 신뢰 정책이 참조할 OIDC Provider.
#
# eksctl이 `iam.withOIDC: true`로 이미 만들어 뒀다 - 여기서는 조회만 한다.
data "aws_iam_openid_connect_provider" "this" {
  count = var.enable_karpenter ? 1 : 0

  url = data.aws_eks_cluster.this[0].identity[0].oidc[0].issuer
}
