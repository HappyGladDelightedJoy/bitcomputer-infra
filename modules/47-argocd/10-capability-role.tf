# EKS Capability for Argo CD 가 맡는 IAM 역할.
#
# 관리형 Argo CD 는 AWS 컨트롤 플레인에서 돈다. Git 저장소와 ECR 차트를 읽는
# 주체가 클러스터 노드가 아니라 이 역할이라서, NAT 없는 VPC 에서도 GitHub 를
# 읽을 수 있다 - 자체 호스팅 ArgoCD 로는 불가능했던 지점이다(설계 문서 2.6절).
#
# 이 역할은 세 가지만 한다.
#   1. CodeConnections 로 gitops 레포 읽기 (20-codeconnections.tf 의 connection)
#   2. ECR 에서 Helm 차트 pull (emr/charts/bitcomputer, emr/mirror/*)
#   3. EKS access entry 로 클러스터에 배포 (30-cluster-access.tf)
# Secrets Manager 나 CodeCommit 권한은 주지 않는다 - 쓰지 않는다.

data "aws_iam_policy_document" "argocd_capability_assume_role" {
  statement {
    sid     = "AllowEksCapabilities"
    effect  = "Allow"
    actions = ["sts:AssumeRole", "sts:TagSession"]

    principals {
      type        = "Service"
      identifiers = ["capabilities.eks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "argocd_capability" {
  name        = "${var.name_prefix}-argocd-capability"
  description = "IAM capability role for the EKS managed Argo CD capability"

  assume_role_policy   = data.aws_iam_policy_document.argocd_capability_assume_role.json
  max_session_duration = 3600

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-argocd-capability"
  })
}

# ECR 차트 pull. AWS 문서가 권장하는 관리형 정책 그대로 -
# ecr:GetAuthorizationToken · BatchGetImage · GetDownloadUrlForLayer.
# 이 정책이 있으면 ArgoCD repository secret 이 필요 없다(이전 설계의
# argocd-ecr-credentials CronJob 이 하던 일이 IAM 으로 대체된다).
resource "aws_iam_role_policy_attachment" "argocd_capability_ecr_pull" {
  role       = aws_iam_role.argocd_capability.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryPullOnly"
}

data "aws_iam_policy_document" "argocd_capability_codeconnections" {
  statement {
    sid    = "UseGitHubConnection"
    effect = "Allow"

    actions = [
      "codeconnections:UseConnection",
      "codeconnections:GetConnection",
    ]

    # 이 프로젝트의 connection 하나로만 좁힌다. 같은 계정의 다른 connection 을
    # 이 역할로 읽을 수 없게 하는 경계다.
    resources = [aws_codeconnections_connection.github.arn]
  }
}

resource "aws_iam_role_policy" "argocd_capability_codeconnections" {
  name   = "${var.name_prefix}-argocd-codeconnections"
  role   = aws_iam_role.argocd_capability.id
  policy = data.aws_iam_policy_document.argocd_capability_codeconnections.json
}
