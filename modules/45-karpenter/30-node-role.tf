# Karpenter가 새로 띄우는 EC2 노드가 assume하는 역할.
#
# EC2NodeClass가 이 역할이 아니라 아래에서 만드는 인스턴스 프로파일을
# `spec.instanceProfile`로 직접 참조한다 - IAM에는 VPC 엔드포인트가 없어서
# (15-vpc-endpoints 목록에 iam이 없다), 컨트롤러가 인스턴스 프로파일을
# 런타임에 만들게 두면 그 IAM API 호출이 막힌다. 프로파일을 Terraform이
# 미리 만들어 이름만 넘기면 그 호출 자체가 필요 없다.
resource "aws_iam_role" "karpenter_node" {
  count = var.enable_karpenter ? 1 : 0

  name = "${var.name_prefix}-karpenter-node"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-karpenter-node"
  })
}

locals {
  # Karpenter 공식 문서가 요구하는 최소 관리형 정책 4개.
  # eksctl 관리형 노드그룹(system)의 노드 역할과 동일한 구성이다.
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

resource "aws_iam_instance_profile" "karpenter_node" {
  count = var.enable_karpenter ? 1 : 0

  name = "${var.name_prefix}-karpenter-node"
  role = aws_iam_role.karpenter_node[0].name

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-karpenter-node"
  })
}

# authenticationMode: API_AND_CONFIG_MAP인 클러스터에서 새 노드 역할이
# 클러스터에 join하려면 access entry가 있어야 한다 - aws-auth ConfigMap을
# 손으로 건드리지 않기 위해 API 방식을 쓴다.
#
# type = EC2_LINUX는 EKS Auto Mode가 아닌, 우리가 직접 노드를 관리하는
# 일반 리눅스 노드용 access entry 타입이다.
resource "aws_eks_access_entry" "karpenter_node" {
  count = var.enable_karpenter ? 1 : 0

  cluster_name  = var.cluster_name
  principal_arn = aws_iam_role.karpenter_node[0].arn
  type          = "EC2_LINUX"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-karpenter-node"
  })
}
