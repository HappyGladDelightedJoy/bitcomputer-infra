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

# bitcomputer-gitops의 chart.yml 워크플로가 role-to-assume 값으로 사용
output "github_actions_gitops_role_arn" {
  description = "ARN of the ECR push role for bitcomputer-gitops GitHub Actions"
  value       = aws_iam_role.github_actions_gitops.arn
}

# bitcomputer-emr 의 ci.yml 이 role-to-assume 값으로 사용한다.
# 앱 레포 GitHub variable `AWS_CI_ROLE_ARN` 에 이 값을 넣는다.
output "github_actions_app_role_arn" {
  description = "ARN of the ECR image push role for bitcomputer-emr GitHub Actions"
  value       = aws_iam_role.github_actions_app.arn
}

output "github_actions_mirror_role_arn" {
  description = "ARN of the emr/mirror/* push role for the bitcomputer-gitops mirror workflow"
  value       = aws_iam_role.github_actions_mirror.arn
}

output "ecr_repository_urls" {
  description = "ECR Repository 이름별 URL"
  value = {
    for name, repository in aws_ecr_repository.this :
    name => repository.repository_url
  }
}

# scripts/bake_bastion_ami.py 는 이름으로 찾는다. 이 값은 확인용이다.
output "bastion_image_pipeline_arn" {
  description = "ARN of the Image Builder pipeline that bakes the Bastion AMI"
  value       = aws_imagebuilder_image_pipeline.bastion.arn
}
