output "capability_role_arn" {
  description = "Argo CD capability 역할 ARN. eksctl argocd-capability.yaml 의 roleArn"
  value       = aws_iam_role.argocd_capability.arn
}

output "codeconnections_connection_arn" {
  description = "GitHub CodeConnections connection ARN. 콘솔에서 승인해야 AVAILABLE 이 된다"
  value       = aws_codeconnections_connection.github.arn
}

output "codeconnections_connection_status" {
  description = "PENDING 이면 콘솔에서 GitHub 승인이 아직이다"
  value       = aws_codeconnections_connection.github.connection_status
}

# ARN 의 마지막 세그먼트가 connection-id 다:
#   arn:aws:codeconnections:<리전>:<계정>:connection/<connection-id>
output "gitops_repo_url" {
  description = "gitops 의 argocd/*.yaml 에 적을 git repoURL (CodeConnections 형식)"
  value = format(
    "https://codeconnections.%s.amazonaws.com/git-http/%s/%s/%s/%s/%s.git",
    data.aws_region.current.region,
    data.aws_caller_identity.current.account_id,
    data.aws_region.current.region,
    element(split("/", aws_codeconnections_connection.github.arn), 1),
    var.github_owner,
    var.gitops_repository,
  )
}

output "cluster_arn" {
  description = "gitops bootstrap/cluster-in-cluster.yaml 의 server 에 적을 EKS 클러스터 ARN"
  value = format(
    "arn:aws:eks:%s:%s:cluster/%s",
    data.aws_region.current.region,
    data.aws_caller_identity.current.account_id,
    var.cluster_name,
  )
}
