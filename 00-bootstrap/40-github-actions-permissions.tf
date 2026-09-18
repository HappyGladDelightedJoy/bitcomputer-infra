# GitHub Actions가 관리할 수 있는 IAM 리소스의 범위를 프로젝트명과 환경(dev/prod) 접두사로 제한
locals {
  github_actions_project_role_arns = [
    "arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/${var.project_name}-dev-*",
    "arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/${var.project_name}-prod-*",
    # eksctl 이 만드는 IRSA 역할·노드그룹 역할. CI 가 eksctl 을 돌리려면 필요하다.
    "arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/eksctl-${var.project_name}-*"
  ]

  github_actions_project_policy_arns = [
    "arn:aws:iam::${data.aws_caller_identity.current.account_id}:policy/${var.project_name}-dev-*",
    "arn:aws:iam::${data.aws_caller_identity.current.account_id}:policy/${var.project_name}-prod-*",
    "arn:aws:iam::${data.aws_caller_identity.current.account_id}:policy/eksctl-${var.project_name}-*"
  ]

  github_actions_project_instance_profile_arns = [
    "arn:aws:iam::${data.aws_caller_identity.current.account_id}:instance-profile/${var.project_name}-dev-*",
    "arn:aws:iam::${data.aws_caller_identity.current.account_id}:instance-profile/${var.project_name}-prod-*",
    "arn:aws:iam::${data.aws_caller_identity.current.account_id}:instance-profile/eksctl-${var.project_name}-*"
  ]

  # 프로젝트 Role에 연결할 수 있는 AWS 관리형 정책을 제한
  github_actions_approved_aws_policy_arns = [
    "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore",
    "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForBackup",
    "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForRestores",
    # 45-karpenter 노드 역할 · eksctl 노드그룹 · 47-argocd · Container Insights
    "arn:aws:iam::aws:policy/AmazonEKSWorkerNodePolicy",
    "arn:aws:iam::aws:policy/AmazonEKS_CNI_Policy",
    "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryPullOnly",
    "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly",
    "arn:aws:iam::aws:policy/CloudWatchAgentServerPolicy",
    "arn:aws:iam::aws:policy/AmazonEBSCSIDriverPolicy",
    "arn:aws:iam::aws:policy/service-role/AmazonEFSCSIDriverPolicy",
    "arn:aws:iam::aws:policy/AmazonEKSClusterPolicy",
    "arn:aws:iam::aws:policy/AmazonEKSVPCResourceController"
  ]
}

# IAM·Organiztions·Account를 제외한 AWS 서비스 관리 권한
# VPC, RDS, EFS, S3, ElastiCache, AmazonMQ, CloudFront, WAF 등의 Terraform 리소스 구축에 사용
#
# 관측 자원도 여기서 덮인다 - CloudWatch 지표 필터·쿼리 정의·경보·메트릭 스트림,
# Firehose, Secrets Manager, SNS, CloudTrail, VPC Flow Logs, ElastiCache 로그 전달.
# 교차 리전 인터페이스 엔드포인트가 요구하는 vpce:AllowMultiRegion 은 권한 전용
# action 인데, NotAction 이 iam·organizations·account 만 빼므로 포함된다. 리전
# 조건이 없어 us-east-1 자원도 같다. IAM 이 필요한 PassRole 만 아래에서 더한다.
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
      "iam:UpdateRoleDescription",
      # 인라인 정책. 45-karpenter 컨트롤러 역할과 47-argocd 의 CodeConnections
      # 정책이 aws_iam_role_policy(인라인)다 - 이게 없으면 CI 가 그 둘을 못 만든다.
      "iam:PutRolePolicy",
      "iam:GetRolePolicy",
      "iam:DeleteRolePolicy"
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

  # Terraform이 만든 프로젝트 Role을 승인한 서비스에만 전달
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
        "ec2.amazonaws.com",
        # eksctl(클러스터·노드그룹 역할) 과 Argo CD capability 역할 전달
        "eks.amazonaws.com",
        "capabilities.eks.amazonaws.com",
        # 60-observability: 메트릭 스트림이 Firehose 에 쓰는 역할, Firehose 가
        # S3 백업·Secrets Manager 키를 읽는 역할
        "streams.metrics.cloudwatch.amazonaws.com",
        "firehose.amazonaws.com",
        # Flow Logs(REJECT) 와 CloudTrail 이 CloudWatch Logs 에 쓰는 역할
        "vpc-flow-logs.amazonaws.com",
        "cloudtrail.amazonaws.com"
      ]
    }
  }

  # 선택적 prod edge 로그: 프로젝트의 다른 역할을 Lambda/Logs에 전달할 수는 없다.
  # 모듈의 두 역할 이름과 일치시킨다. 서비스별로 분리해 서로의 역할도 전달하지 못한다.
  statement {
    sid       = "PassEdgeSanitizerRoleToLambda"
    effect    = "Allow"
    actions   = ["iam:PassRole"]
    resources = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/${var.project_name}-prod-edge-log-sanitizer"]

    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["lambda.amazonaws.com"]
    }
  }

  statement {
    sid       = "PassWafSubscriptionRoleToLogs"
    effect    = "Allow"
    actions   = ["iam:PassRole"]
    resources = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/${var.project_name}-prod-waf-sanitized-log-subscription"]

    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["logs.amazonaws.com"]
    }
  }

  # eksctl `iam.withOIDC: true` 가 클러스터의 OIDC 공급자를 만든다. 계정당
  # 공급자 URL 은 클러스터마다 다르므로 Resource 를 이름으로 좁히지 못한다.
  statement {
    sid    = "ManageEksOidcProvider"
    effect = "Allow"

    actions = [
      "iam:CreateOpenIDConnectProvider",
      "iam:DeleteOpenIDConnectProvider",
      "iam:GetOpenIDConnectProvider",
      "iam:TagOpenIDConnectProvider",
      "iam:ListOpenIDConnectProviderTags"
    ]

    resources = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:oidc-provider/oidc.eks.*"]
  }

  # 45-karpenter 의 data "aws_iam_openid_connect_provider" 는 URL 로 찾는다.
  # 공급자 목록을 받아 URL 을 맞춰 보는 방식이라 Get 만으로는 모자라고,
  # ListOpenIDConnectProviders 는 리소스 수준 권한을 지원하지 않아 * 여야 한다.
  statement {
    sid       = "ListOidcProviders"
    effect    = "Allow"
    actions   = ["iam:ListOpenIDConnectProviders"]
    resources = ["*"]
  }

  # EKS·ELB·Inspector 가 처음 쓰일 때 만드는 서비스 연결 역할. PowerUserAccess 에
  # 없어 첫 apply 가 여기서 막힌다.
  statement {
    sid       = "CreateServiceLinkedRoles"
    effect    = "Allow"
    actions   = ["iam:CreateServiceLinkedRole"]
    resources = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/aws-service-role/*"]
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
