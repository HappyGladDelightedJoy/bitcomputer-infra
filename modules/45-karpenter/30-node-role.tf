# Karpenter가 생성하는 EC2 Node가 Assume할 IAM Role
data "aws_iam_policy_document" "karpenter_node_assume" {
  count = var.enable_karpenter ? 1 : 0

  statement {
    sid     = "EC2AssumeRole"
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "karpenter_node" {
  count = var.enable_karpenter ? 1 : 0

  name               = "${var.name_prefix}-karpenter-node"
  description        = "IAM role for EC2 nodes created by Karpenter"
  assume_role_policy = data.aws_iam_policy_document.karpenter_node_assume[0].json

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-karpenter-node"
  })
}

locals {
  karpenter_node_managed_policy_names = var.enable_karpenter ? setunion(
    toset([
      "AmazonEKSWorkerNodePolicy",
      "AmazonEKS_CNI_Policy",
      "AmazonEC2ContainerRegistryPullOnly",
      "AmazonSSMManagedInstanceCore",
    ]),
    # Container Insights 에이전트가 노드 역할로 메트릭·로그를 쓴다.
    var.enable_cloudwatch_observability ? toset(["CloudWatchAgentServerPolicy"]) : toset([]),
  ) : toset([])
}

resource "aws_iam_role_policy_attachment" "karpenter_node" {
  for_each = local.karpenter_node_managed_policy_names

  role       = aws_iam_role.karpenter_node[0].name
  policy_arn = "arn:${data.aws_partition.current[0].partition}:iam::aws:policy/${each.value}"
}

# IAM Interface Endpoint가 없으므로 Karpenter가 런타임에 생성하지 않도록 Terraform에서 Instance Profile을 미리 생성
resource "aws_iam_instance_profile" "karpenter_node" {
  count = var.enable_karpenter ? 1 : 0

  name = "${var.name_prefix}-karpenter-node"
  role = aws_iam_role.karpenter_node[0].name

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-karpenter-node"
  })
}

# EC2NodeClass가 위 Instance Profile을 사용해 만든 Node가 EKS Cluster에 인증될 수 있도록 Access Entry를 등록
resource "aws_eks_access_entry" "karpenter_node" {
  count = var.enable_karpenter ? 1 : 0

  cluster_name  = var.cluster_name
  principal_arn = aws_iam_role.karpenter_node[0].arn
  type          = "EC2_LINUX"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-karpenter-node"
  })
}

# 세션 기본 설정 문서(40-platform)는 계정·리전 공용이라 노드로 여는 세션도 스트리밍한다.
# 쓰기 권한이 없으면 SSM Agent 가 경고만 남기고 기록 없이 세션을 열어 감사에서 빠진다.
# Bastion 과 같은 권한을 같은 플래그 뒤에 붙인다 - 끄면 이 정책만 빠진다.
resource "aws_iam_role_policy" "karpenter_node_session_logs" {
  count = var.enable_karpenter && var.enable_session_logging ? 1 : 0

  name = "${var.name_prefix}-karpenter-node-session-logs"
  role = aws_iam_role.karpenter_node[0].name

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "WriteSessionLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"]
        Resource = ["${var.session_log_group_arn}:*"]
      },
      {
        Sid      = "FindSessionLogGroup"
        Effect   = "Allow"
        Action   = ["logs:DescribeLogGroups"]
        Resource = ["*"]
      }
    ]
  })
}
