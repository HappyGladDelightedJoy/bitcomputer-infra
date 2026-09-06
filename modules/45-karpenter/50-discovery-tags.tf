# EC2NodeClass가 선택할 EKS Cluster Security Group에 Karpenter Discovery Tag를 추가한다.
resource "aws_ec2_tag" "cluster_security_group_karpenter_discovery" {
  count = var.enable_karpenter ? 1 : 0

  resource_id = data.aws_eks_cluster.this[0].vpc_config[0].cluster_security_group_id
  key         = "karpenter.sh/discovery"
  value       = var.cluster_name
}
