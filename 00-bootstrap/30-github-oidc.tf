# GitHub Actions이 AWS STS에 OIDC 토큰을 제출할 수 있도록 AWS 계정에 GitHub를 외부 Identity Provider로 등록

# 이 Provider는 AWS 계정당 GitHub URL 기준으로 하나만 생성
resource "aws_iam_openid_connect_provider" "github_actions" {
  url = "https://token.actions.githubusercontent.com"

  # 공식 aws-actions/configure-aws-credentials Action이 사용하는 Audience
  client_id_list = [
    "sts.amazonaws.com"
  ]
}

# GitHub Actions가 발급한 OIDC 토큰을 검사해 Terraform 실행용 IAM Role을 맡을 수 있는 주체는 제한
data "aws_iam_policy_document" "github_actions_assume_role" {
  statement {
    sid     = "AllowGitHubActionsFromMain"
    effect  = "Allow"
    actions = ["sts:AssumeRoleWithWebIdentity"]

    # 이 Terraform에서 생성한 GitHub OIDC 공급자만 신뢰
    principals {
      type = "Federated"
      identifiers = [
        aws_iam_openid_connect_provider.github_actions.arn
      ]
    }

    # AWS STS용으로 발급된 OIDC 토큰만 허용
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    # 지정한 저장소의 main 브랜치만 이 Role을 맡을 수 있다.
    # GitHub의 변경 불가능한 Owner ID와 Repository ID를 포함해 저장소 이름이 변경되거나 재사용되는 위험을 줄인다.
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values = [
        "repo:HappyGladDelightedJoy@322084619/bitcomputer-infra@1353379059:ref:refs/heads/release"
      ]
    }
  }
}

# GitHub Actions이 Terraform을 실행할 때 사용할 IAM Role
# 신뢰 정책만 구성하며, 실제 AWS 리소스 관리 권한은 별도로 연결
resource "aws_iam_role" "github_actions_terraform" {
  name        = "${var.project_name}-github-actions-terraform"
  description = "Terraform execution role for bitcomputer-infra GitHub Actions"

  assume_role_policy   = data.aws_iam_policy_document.github_actions_assume_role.json
  max_session_duration = 3600
}
