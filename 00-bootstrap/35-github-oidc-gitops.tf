# bitcomputer-gitops 저장소의 GitHub Actions가 ECR에 Helm Chart를 push할 때 사용할 Role
#
# bitcomputer-infra(30-github-oidc.tf)의 Terraform 실행 Role과는 별도로 둔다.
# gitops 저장소는 Terraform을 실행하지 않고 ECR OCI Registry에만 접근하므로
# 권한 범위가 훨씬 좁다 — PowerUserAccess를 붙일 이유가 없다.
data "aws_iam_policy_document" "github_actions_gitops_assume_role" {
  statement {
    sid     = "AllowGitHubActionsFromGitopsRepo"
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type = "Federated"
      identifiers = [
        # 30-github-oidc.tf에서 만든 GitHub OIDC Provider를 그대로 재사용한다.
        # AWS 계정당 GitHub URL 기준 Provider는 하나만 존재할 수 있다.
        aws_iam_openid_connect_provider.github_actions.arn
      ]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    # sub 형식이 조직 설정(Immutable ID 사용 여부)에 따라 둘 중 하나로 발급된다.
    # 전환 시점에 어느 쪽이 올지 확정할 수 없으므로 두 형식을 모두 허용하고,
    # 값 자체는 GitHub의 변경 불가능한 Owner ID/Repository ID를 포함한 형식을
    # 우선한다 — 저장소 이름 변경·재사용에 영향받지 않는다.
    #
    # main 브랜치는 envs/prod/values.yaml 갱신·검증(chart.yml)에 쓰고,
    # chart-v* 태그는 Helm Chart를 package+push하는 워크플로에 쓴다.
    condition {
      test     = "StringLike"
      variable = "token.actions.githubusercontent.com:sub"
      values = [
        "repo:HappyGladDelightedJoy@322084619/bitcomputer-gitops@1353378926:ref:refs/heads/release",
        "repo:HappyGladDelightedJoy/bitcomputer-gitops:ref:refs/heads/release",
        "repo:HappyGladDelightedJoy@322084619/bitcomputer-gitops@1353378926:ref:refs/tags/chart-v*",
        "repo:HappyGladDelightedJoy/bitcomputer-gitops:ref:refs/tags/chart-v*",
      ]
    }
  }
}

resource "aws_iam_role" "github_actions_gitops" {
  name        = "${var.project_name}-github-actions-gitops"
  description = "ECR push role for bitcomputer-gitops GitHub Actions"

  assume_role_policy   = data.aws_iam_policy_document.github_actions_gitops_assume_role.json
  max_session_duration = 3600
}

# ECR 인증 토큰 발급은 Resource-level 권한을 지원하지 않아 리소스를 "*"로 둔다.
# 실제 push 대상은 아래 statement에서 emr/charts/bitcomputer 하나로 좁힌다.
data "aws_iam_policy_document" "github_actions_gitops_ecr" {
  statement {
    sid       = "EcrAuth"
    effect    = "Allow"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    sid    = "PushBitcomputerChart"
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

    resources = [
      aws_ecr_repository.this["emr/charts/bitcomputer"].arn
    ]
  }
}

resource "aws_iam_policy" "github_actions_gitops_ecr" {
  name        = "${var.project_name}-github-actions-gitops-ecr"
  description = "ECR push permissions for bitcomputer-gitops GitHub Actions"
  policy      = data.aws_iam_policy_document.github_actions_gitops_ecr.json
}

resource "aws_iam_role_policy_attachment" "github_actions_gitops_ecr" {
  role       = aws_iam_role.github_actions_gitops.name
  policy_arn = aws_iam_policy.github_actions_gitops_ecr.arn
}
