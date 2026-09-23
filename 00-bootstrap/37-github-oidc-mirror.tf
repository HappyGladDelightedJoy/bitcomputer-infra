# 서드파티 미러 전용 역할. gitops 레포의 mirror.yml 워크플로가 쓴다.
#
# 35-github-oidc-gitops.tf 의 역할을 넓히지 않고 하나 더 만드는 이유는
# 자격증명 경계다. 차트 발행 역할은 emr/charts/bitcomputer 하나만 만질 수
# 있어야 한다 — 거기에 emr/mirror/* 를 얹으면 chart.yml 이 뚫렸을 때
# 클러스터에 실제로 뜨는 컨트롤러 이미지(Karpenter · LBC · ESO)까지 밀 수
# 있게 된다. 미러 저장소는 IMMUTABLE 이라 기존 태그를 덮지는 못하지만,
# 새 태그를 심어 두고 Application 을 고치는 PR 을 노리는 경로는 남는다.
#
# 미러는 사람이 dispatch 로만 돌리는 워크플로다. main 에서만 assume 된다.
data "aws_iam_policy_document" "github_actions_mirror_assume_role" {
  statement {
    sid     = "AllowGitHubActionsFromGitopsRepoMain"
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github_actions.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    # 두 형식 모두 허용하는 근거는 35-github-oidc-gitops.tf 와 같다.
    # 태그(chart-v*)는 여기 없다 — 미러는 태그와 무관하다.
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values = [
        "repo:HappyGladDelightedJoy@322084619/bitcomputer-gitops@1353378926:ref:refs/heads/release",
        "repo:HappyGladDelightedJoy/bitcomputer-gitops:ref:refs/heads/release",
      ]
    }
  }
}

resource "aws_iam_role" "github_actions_mirror" {
  name        = "${var.project_name}-github-actions-mirror"
  description = "ECR mirror push role for bitcomputer-gitops mirror workflow"

  assume_role_policy   = data.aws_iam_policy_document.github_actions_mirror_assume_role.json
  max_session_duration = 3600
}

locals {
  mirror_repositories = [
    for name, repository in aws_ecr_repository.this : repository.arn
    if startswith(name, "emr/mirror/")
  ]
}

data "aws_iam_policy_document" "github_actions_mirror_ecr" {
  statement {
    sid       = "EcrAuth"
    effect    = "Allow"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  # DescribeImages 는 멱등성 때문에 필요하다. 스크립트가 push 전에 그 태그가
  # 이미 있는지 보고 건너뛴다(IMMUTABLE 저장소라 재실행이 실패하면 안 된다).
  statement {
    sid    = "PushMirrorArtifacts"
    effect = "Allow"

    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:CompleteLayerUpload",
      "ecr:InitiateLayerUpload",
      "ecr:PutImage",
      "ecr:UploadLayerPart",
      "ecr:BatchGetImage",
      "ecr:DescribeImages",
    ]

    resources = local.mirror_repositories
  }
}

resource "aws_iam_policy" "github_actions_mirror_ecr" {
  name        = "${var.project_name}-github-actions-mirror-ecr"
  description = "ECR push permissions limited to emr/mirror/* repositories"
  policy      = data.aws_iam_policy_document.github_actions_mirror_ecr.json
}

resource "aws_iam_role_policy_attachment" "github_actions_mirror_ecr" {
  role       = aws_iam_role.github_actions_mirror.name
  policy_arn = aws_iam_policy.github_actions_mirror_ecr.arn
}
