# GitHub Actions이 AWS STS에 OIDC 토큰을 제출할 수 있도록 AWS 계정에 GitHub를 외부 Identity Provider로 등록

# 이 Provider는 AWS 계정당 GitHub URL 기준으로 하나만 생성
resource "aws_iam_openid_connect_provider" "github_actions" {
  url = "https://token.actions.githubusercontent.com"

  # 공식 aws-actions/configure-aws-credentials Action이 사용하는 Audience
  client_id_list = [
    "sts.amazonaws.com"
  ]
}
