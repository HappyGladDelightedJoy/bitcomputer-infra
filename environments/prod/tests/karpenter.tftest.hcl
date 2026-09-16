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
      length(aws_ec2_tag.cluster_security_group_karpenter_discovery) == 0 &&
      length(aws_iam_role_policy.karpenter_node_session_logs) == 0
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
      !contains(keys(aws_iam_role_policy_attachment.karpenter_node), "CloudWatchAgentServerPolicy") &&
      length(aws_iam_role_policy.karpenter_node_session_logs) == 0 &&
      output.node_session_log_policy_name == null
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

# 세션 기본 설정 문서는 계정 공용이라 노드로 여는 세션도 스트리밍 대상이다. 쓰기 권한이
# 없으면 기록 없이 열리므로 플래그를 켜면 노드 역할에도 같은 권한이 있어야 한다.
run "session_logging_lets_nodes_write_only_the_session_log_group" {
  command = plan
  module { source = "../../modules/45-karpenter" }
  variables {
    enable_karpenter       = true
    enable_session_logging = true
    session_log_group_arn  = "arn:aws:logs:ap-northeast-2:123456789012:log-group:/aws/ssm/emr-test/sessions"
  }
  assert {
    condition = (
      output.node_session_log_policy_name == "emr-test-karpenter-node-session-logs" &&
      aws_iam_role_policy.karpenter_node_session_logs[0].role == "emr-test-karpenter-node" &&
      jsondecode(aws_iam_role_policy.karpenter_node_session_logs[0].policy).Statement[0].Action == ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"] &&
      jsondecode(aws_iam_role_policy.karpenter_node_session_logs[0].policy).Statement[0].Resource == ["arn:aws:logs:ap-northeast-2:123456789012:log-group:/aws/ssm/emr-test/sessions:*"] &&
      jsondecode(aws_iam_role_policy.karpenter_node_session_logs[0].policy).Statement[1].Action == ["logs:DescribeLogGroups"] &&
      !strcontains(aws_iam_role_policy.karpenter_node_session_logs[0].policy, "logs:CreateLogGroup")
    )
    error_message = "With session logging on, the Karpenter node role must be able to stream into the session log group and nowhere else."
  }
}

run "session_logging_waits_for_the_node_role" {
  command = plan
  module { source = "../../modules/45-karpenter" }
  variables {
    enable_session_logging = true
    session_log_group_arn  = "arn:aws:logs:ap-northeast-2:123456789012:log-group:/aws/ssm/emr-test/sessions"
  }
  assert {
    condition     = length(aws_iam_role_policy.karpenter_node_session_logs) == 0 && output.node_session_log_policy_name == null
    error_message = "Before the cluster phase there is no node role to attach the session log policy to."
  }
}

run "session_logging_requires_the_log_group" {
  command = plan
  module { source = "../../modules/45-karpenter" }
  variables {
    enable_karpenter       = true
    enable_session_logging = true
  }
  expect_failures = [var.session_log_group_arn]
}
