# Bastion EC2가 맡는 IAM Role
data "aws_iam_policy_document" "bastion_assume_role" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "bastion" {
  name        = "${var.name_prefix}-bastion"
  description = "SSM-managed bastion instance role"

  assume_role_policy = data.aws_iam_policy_document.bastion_assume_role.json

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-bastion"
  })
}

# SSM Session Manager 접속에 필요한 최소 관리형 정책
resource "aws_iam_role_policy_attachment" "bastion_ssm" {
  role       = aws_iam_role.bastion.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

# Bastion에서 `aws eks update-kubeconfig`를 실행하려면 클러스터 조회 권한이 필요하다.
# kubectl 자체 권한(RBAC)은 이 역할과 무관하게 EKS Access Entry로 별도 부여한다.
data "aws_iam_policy_document" "bastion_eks_describe" {
  statement {
    effect = "Allow"

    actions = [
      "eks:DescribeCluster",
      "eks:ListClusters",
    ]

    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "bastion_eks_describe" {
  name   = "${var.name_prefix}-bastion-eks-describe"
  role   = aws_iam_role.bastion.id
  policy = data.aws_iam_policy_document.bastion_eks_describe.json
}

resource "aws_iam_instance_profile" "bastion" {
  name = "${var.name_prefix}-bastion"
  role = aws_iam_role.bastion.name

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-bastion"
  })
}
