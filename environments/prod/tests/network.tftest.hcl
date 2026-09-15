mock_provider "aws" {
  mock_data "aws_caller_identity" { defaults = { account_id = "123456789012" } }
  mock_data "aws_partition" { defaults = { partition = "aws" } }
  mock_data "aws_region" { defaults = { region = "ap-northeast-2" } }
}

variables {
  name_prefix               = "emr-test"
  common_tags               = { Environment = "test" }
  vpc_cidr                  = "10.0.0.0/16"
  azs                       = ["ap-northeast-2a", "ap-northeast-2b", "ap-northeast-2c"]
  private_app_subnet_cidrs  = ["10.0.10.0/24", "10.0.11.0/24", "10.0.12.0/24"]
  private_data_subnet_cidrs = ["10.0.20.0/24", "10.0.21.0/24", "10.0.22.0/24"]
  eks_cluster_name          = "emr-test"
}

run "flow_logs_stay_off_until_the_pipeline_is_enabled" {
  command = plan
  module { source = "../../modules/10-network" }
  assert {
    condition = (
      length(aws_flow_log.reject) == 0 &&
      length(aws_cloudwatch_log_group.flow_logs) == 0 &&
      length(aws_iam_role.flow_logs) == 0 &&
      output.flow_log_group_name == null
    )
    error_message = "With the flag off the live VPC must plan no flow log resources."
  }
}

run "flow_logs_send_only_rejected_traffic_to_cloudwatch" {
  command = plan
  module { source = "../../modules/10-network" }
  variables { enable_flow_logs = true }
  assert {
    condition = (
      aws_flow_log.reject[0].traffic_type == "REJECT" &&
      aws_flow_log.reject[0].log_destination_type == "cloud-watch-logs" &&
      aws_flow_log.reject[0].max_aggregation_interval == 600 &&
      output.flow_log_group_name == "/aws/vpc/emr-test/flow-logs-reject" &&
      aws_cloudwatch_log_group.flow_logs[0].retention_in_days == 14
    )
    error_message = "Flow logs must record REJECT only, in the default format, to the named log group."
  }
  assert {
    condition = (
      jsondecode(aws_iam_role.flow_logs[0].assume_role_policy).Statement[0].Principal.Service == "vpc-flow-logs.amazonaws.com" &&
      jsondecode(aws_iam_role.flow_logs[0].assume_role_policy).Statement[0].Condition.StringEquals["aws:SourceAccount"] == "123456789012" &&
      jsondecode(aws_iam_role.flow_logs[0].assume_role_policy).Statement[0].Condition.ArnLike["aws:SourceArn"] == "arn:aws:ec2:ap-northeast-2:123456789012:vpc-flow-log/*"
    )
    error_message = "Only this account's flow logs may assume the delivery role."
  }
}
