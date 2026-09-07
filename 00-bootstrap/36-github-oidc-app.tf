# bitcomputer-emr(앱 소스) 저장소의 GitHub Actions가 컨테이너 이미지를 ECR에
# push할 때 사용할 Role
#
# PoC 동안은 손으로 만든 `bitcomputer-ci-ecr` 역할이 이 일을 했다. 그 역할은
# Terraform 밖에 있었고, 계정을 PoC 이전으로 되돌리면서 함께 지웠다. 이제
# 앱 CI 가 쓰는 역할도 여기서 만든다 — 계정의 GitHub OIDC 자원은 전부 이 층
# 하나가 소유한다.
#
# gitops 역할(35-github-oidc-gitops.tf)과 나뉘어 있는 이유는 자격증명 경계다.
# 앱 CI 는 이미지 저장소에만, gitops CI 는 차트 저장소에만 쓴다. 한 역할로
# 합치면 어느 한 레포의 워크플로가 뚫렸을 때 다른 쪽 산출물까지 바꿀 수 있다.
data "aws_iam_policy_document" "github_actions_app_assume_role" {
  statement {
    sid     = "AllowGitHubActionsFromAppRepo"
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type = "Federated"
      identifiers = [
        aws_iam_openid_connect_provider.github_actions.arn
      ]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    # sub 두 형식을 모두 허용한다 — 35-github-oidc-gitops.tf 의 설명과 같다.
    # 2026-09-03 에 실제로 immutable 형식(owner@ID/repo@ID)이 발급되어, legacy
    # 형식만 두었던 신뢰 정책이 sts:AssumeRoleWithWebIdentity 에서 거부됐다.
    #
    # main 만 허용한다. PR 워크플로는 빌드·스캔까지만 하고 push 하지 않으므로
    # 이 역할이 필요 없다(앱 레포 ci.yml 의 build-push 잡은 main 에서만 push).
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values = [
        "repo:HappyGladDelightedJoy@322084619/bitcomputer-emr@1353378773:ref:refs/heads/main",
        "repo:HappyGladDelightedJoy/bitcomputer-emr:ref:refs/heads/main",
      ]
    }
  }
}

resource "aws_iam_role" "github_actions_app" {
  name        = "${var.project_name}-github-actions-app"
  description = "ECR image push role for bitcomputer-emr GitHub Actions"

  assume_role_policy   = data.aws_iam_policy_document.github_actions_app_assume_role.json
  max_session_duration = 3600
}

locals {
  # 앱 CI 가 미는 것은 애플리케이션 이미지뿐이다. 차트(emr/charts/*)는 gitops
  # 역할이, 미러(emr/mirror/*)는 사람이 scripts/mirror-images.sh 로 민다.
  # 여기서 제외해 두면 앱 워크플로가 실수로 미러 태그를 덮는 일이 없다.
  app_image_repositories = [
    for name, repository in aws_ecr_repository.this : repository.arn
    if !startswith(name, "emr/charts/") && !startswith(name, "emr/mirror/")
  ]
}

data "aws_iam_policy_document" "github_actions_app_ecr" {
  statement {
    sid       = "EcrAuth"
    effect    = "Allow"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    sid    = "PushAppImages"
    effect = "Allow"

    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:CompleteLayerUpload",
      "ecr:InitiateLayerUpload",
      "ecr:PutImage",
      "ecr:UploadLayerPart",
      "ecr:BatchGetImage",
      # 같은 sha 태그를 재사용할 때 기존 이미지를 내려받아 다시 스캔한다.
      "ecr:GetDownloadUrlForLayer",
      "ecr:DescribeImages",
      # 앱 CI 가 스캔 뒤 같은 이미지를 sha 태그로 조회한다. 태그 이동
      # (batch-delete-image)은 주지 않는다 — IMMUTABLE 저장소에서 태그를
      # 옮기는 일은 사람이 한다.
      "ecr:ListImages",
    ]

    resources = local.app_image_repositories
  }
}

resource "aws_iam_policy" "github_actions_app_ecr" {
  name        = "${var.project_name}-github-actions-app-ecr"
  description = "ECR image push permissions for bitcomputer-emr GitHub Actions"
  policy      = data.aws_iam_policy_document.github_actions_app_ecr.json
}

resource "aws_iam_role_policy_attachment" "github_actions_app_ecr" {
  role       = aws_iam_role.github_actions_app.name
  policy_arn = aws_iam_policy.github_actions_app_ecr.arn
}
