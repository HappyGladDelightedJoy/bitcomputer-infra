/*
output "state_bucket_name" {
  description = "Name of the S3 bucket used for Terraform state"
  value       = aws_s3_bucket.terraform_state.bucket
}

# 이후 Terraform 실행 Role의 최소 권한 IAM Policy 작성에 사용
output "state_bucket_arn" {
  description = "ARN of the S3 bucket used for Terraform state"
  value       = aws_s3_bucket.terraform_state.arn
}

output "state_bucket_region" {
  description = "AWS region of the Terraform state bucket"
  value       = var.aws_region
}

# GitHub Actions Workflow의 role-to-assume 값으로 사용할 Role ARN
output "github_actions_terraform_role_arn" {
  description = "ARN of the Terraform execution role for GitHub Actions"
  value       = aws_iam_role.github_actions_terraform.arn
}
*/
