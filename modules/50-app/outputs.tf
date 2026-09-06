output "s3_service_accounts" {
  description = "GitOps에 연결할 ServiceAccount 이름/namespace/IRSA ARN. 역할 생성만으로 파드 권한은 바뀌지 않는다."
  value = { for name, access in local.s3_workloads : name => {
    namespace       = access.namespace
    service_account = access.service_account
    role_arn        = aws_iam_role.s3[name].arn
  } }
}
