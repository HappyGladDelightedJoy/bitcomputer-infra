mock_provider "aws" {
  mock_data "aws_partition" { defaults = { partition = "aws" } }
  mock_data "aws_region" { defaults = { region = "ap-northeast-2" } }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
  mock_data "aws_eks_cluster" {
    defaults = {
      identity   = [{ oidc = [{ issuer = "https://oidc.eks.ap-northeast-2.amazonaws.com/id/EXAMPLE" }] }]
      vpc_config = [{ cluster_security_group_id = "sg-11111111" }]
    }
  }
  mock_data "aws_iam_openid_connect_provider" {
    defaults = {
      arn = "arn:aws:iam::123456789012:oidc-provider/oidc.eks.ap-northeast-2.amazonaws.com/id/EXAMPLE"
      url = "oidc.eks.ap-northeast-2.amazonaws.com/id/EXAMPLE"
    }
  }
}

variables {
  name_prefix  = "emr-test"
  common_tags  = { Environment = "test" }
  cluster_name = "emr-test"
}

run "foundation_skips_cluster_lookup_and_karpenter_resources" {
  command = plan
  module { source = "../../modules/45-karpenter" }
  assert {
    condition = (
      length(data.aws_eks_cluster.this) == 0 &&
      length(aws_iam_instance_profile.karpenter_node) == 0 &&
      length(aws_ec2_tag.cluster_security_group_karpenter_discovery) == 0
    )
    error_message = "Karpenter must be fully gated until EKS exists."
  }
}

run "cluster_phase_precreates_profile_and_tags_the_cluster_security_group" {
  command = plan
  module { source = "../../modules/45-karpenter" }
  variables { enable_karpenter = true }
  assert {
    condition = (
      output.node_instance_profile_name == "emr-test-karpenter-node" &&
      aws_ec2_tag.cluster_security_group_karpenter_discovery[0].resource_id == "sg-11111111" &&
      aws_ec2_tag.cluster_security_group_karpenter_discovery[0].value == "emr-test" &&
      !contains(keys(aws_iam_role_policy_attachment.karpenter_node), "CloudWatchAgentServerPolicy")
    )
    error_message = "NAT-free Karpenter needs a precreated instance profile and the EKS discovery tag."
  }
}

run "observability_adds_node_permissions_only_when_enabled" {
  command = plan
  module { source = "../../modules/45-karpenter" }
  variables {
    enable_karpenter                = true
    enable_cloudwatch_observability = true
  }
  assert {
    condition     = contains(keys(aws_iam_role_policy_attachment.karpenter_node), "CloudWatchAgentServerPolicy")
    error_message = "Enabling the CloudWatch agent must also grant the node's publishing permissions."
  }
}
