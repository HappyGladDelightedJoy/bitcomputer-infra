# GitHub 로 가는 CodeConnections connection.
#
# 테라폼이 만드는 것은 PENDING 상태의 connection 뿐이다. GitHub 쪽 OAuth 승인은
# 콘솔에서 사람이 한 번 해야 한다(Developer Tools > Connections > 이 connection
# > "Update pending connection"). 승인 전에는 Argo CD 가 저장소를 읽지 못하고
# connection_status 출력이 PENDING 으로 남는다.
#
# 관리형 Argo CD 의 git repoURL 은 이 connection 의 ARN 에서 유도된다:
#   https://codeconnections.<리전>.amazonaws.com/git-http/<계정>/<리전>/<connection-id>/<owner>/<repo>.git
# outputs.tf 의 gitops_repo_url 이 그 URL 을 그대로 만들어 준다 - gitops 의
# argocd/*.yaml 에 옮겨 적는다.
#
# connection 은 클러스터와 같은 리전에 있어야 한다(AWS 제약).

resource "aws_codeconnections_connection" "github" {
  name          = "${var.name_prefix}-github"
  provider_type = "GitHub"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-github"
  })
}
