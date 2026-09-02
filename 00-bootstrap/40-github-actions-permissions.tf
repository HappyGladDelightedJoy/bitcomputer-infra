# GitHub Actions가 관리할 수 있는 IAM 리소스의 범위를 프로젝트명과 환경(dev/prod) 접두사로 제한
locals {
  github_actions_project_role_arns = [
    "arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/${var.project_name}-dev-*",
    "arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/${var.project_name}-prod-*"
  ]

  github_actions_project_policy_arns = [
    "arn:aws:iam::${data.aws_caller_identity.current.account_id}:policy/${var.project_name}-dev-*",
    "arn:aws:iam::${data.aws_caller_identity.current.account_id}:policy/${var.project_name}-prod-*"
  ]

  github_actions_project_instance_profile_arns = [
    "arn:aws:iam::${data.aws_caller_identity.current.account_id}:instance-profile/${var.project_name}-dev-*",
    "arn:aws:iam::${data.aws_caller_identity.current.account_id}:instance-profile/${var.project_name}-prod-*"
  ]

  # 프로젝트 Role에 연결할 수 있는 AWS 관리형 정책을 제한
  github_actions_approved_aws_policy_arns = [
    "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore",
    "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForBackup",
    "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForRestores"
  ]
}

# IAM·Organiztions·Account를 제외한 AWS 서비스 관리 권한
# VPC, RDS, EFS, S3, ElastiCache, AmazonMQ, CloudFront, WAF 등의 Terraform 리소스 구축에 사용
resource "aws_iam_role_policy_attachment" "github_actions_power_user" {
  role       = aws_iam_role.github_actions_terraform.name
  policy_arn = "arn:aws:iam::aws:policy/PowerUserAccess"
}

# PowerUserAccess가 제외하는 IAM 중 프로젝트 구축에 필요한 범위만 추가
data "aws_iam_policy_document" "github_actions_project_iam" {
  # Terraform Provider가 IAM 리소스 상태를 조회하는 데 필요한 읽기 권한
  statement {
    sid    = "ReadIAMMetadata"
    effect = "Allow"

    actions = [
      "iam:GetAccountSummary",
      "iam:GetPolicy",
      "iam:GetPolicyVersion",
      "iam:ListInstanceProfiles",
      "iam:ListPolicies",
      "iam:ListPolicyVersions",
      "iam:ListRoles"
    ]

    resources = ["*"]
  }

  # dev/prod 프로젝트 Role만 생성·수정·삭제
  # GitHub Actions 자신의 Role은 이름이 이 패턴과 달라 수정할 수 없다.
  statement {
    sid    = "ManageProjectRoles"
    effect = "Allow"

    actions = [
      "iam:CreateRole",
      "iam:DeleteRole",
      "iam:GetRole",
      "iam:ListAttachedRolePolicies",
      "iam:ListInstanceProfilesForRole",
      "iam:ListRolePolicies",
      "iam:ListRoleTags",
      "iam:TagRole",
      "iam:UntagRole",
      "iam:UpdateAssumeRolePolicy",
      "iam:UpdateRole",
      "iam:UpdateRoleDescription"
    ]

    resources = local.github_actions_project_role_arns
  }

  # dev/prod 프로젝트용 Customer Managed Policy만 관리
  statement {
    sid    = "ManageProjectPolicies"
    effect = "Allow"

    actions = [
      "iam:CreatePolicy",
      "iam:CreatePolicyVersion",
      "iam:DeletePolicy",
      "iam:DeletePolicyVersion",
      "iam:ListEntitiesForPolicy",
      "iam:ListPolicyTags",
      "iam:SetDefaultPolicyVersion",
      "iam:TagPolicy",
      "iam:UntagPolicy"
    ]

    resources = local.github_actions_project_policy_arns
  }

  # 프로젝트 Role에는 프로젝트 정책 또는 승인된 AWS 관리형 정책만 연결하거나 분리
  statement {
    sid    = "AttachApprovedPoliciesToProjectRoles"
    effect = "Allow"

    actions = [
      "iam:AttachRolePolicy",
      "iam:DetachRolePolicy"
    ]

    resources = local.github_actions_project_role_arns

    condition {
      test     = "ArnLike"
      variable = "iam:PolicyARN"
      values = concat(
        local.github_actions_project_policy_arns,
        local.github_actions_approved_aws_policy_arns
      )
    }
  }

  # Bastion 등 EC2에 IAM Role을 연결할 때 필요한 Instance Profile 관리 권한
  statement {
    sid    = "ManageProjectInstanceProfiles"
    effect = "Allow"

    actions = [
      "iam:AddRoleToInstanceProfile",
      "iam:CreateInstanceProfile",
      "iam:DeleteInstanceProfile",
      "iam:GetInstanceProfile",
      "iam:RemoveRoleFromInstanceProfile",
      "iam:TagInstanceProfile",
      "iam:UntagInstanceProfile"
    ]

    resources = concat(
      local.github_actions_project_instance_profile_arns,
      local.github_actions_project_role_arns
    )
  }

  # Terraform이 만든 프로젝트 Role을 EC2와 AWS Backup에만 전달
  statement {
    sid       = "PassProjectRolesToApprovedServices"
    effect    = "Allow"
    actions   = ["iam:PassRole"]
    resources = local.github_actions_project_role_arns

    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values = [
        "backup.amazonaws.com",
        "ec2.amazonaws.com"
      ]
    }
  }
}

# 위의 프로젝트 IAM 권한을 Customer Managed Policy로 만든다.
resource "aws_iam_policy" "github_actions_project_iam" {
  name        = "${var.project_name}-github-actions-project-iam"
  description = "Project-scoped IAM permissions for Terraform GitHub Actions"
  policy      = data.aws_iam_policy_document.github_actions_project_iam.json
}

# 프로젝트 IAM 정책을 GitHub Actions Role에 연결
resource "aws_iam_role_policy_attachment" "github_actions_project_iam" {
  role       = aws_iam_role.github_actions_terraform.name
  policy_arn = aws_iam_policy.github_actions_project_iam.arn
}
