mock_provider "aws" {
  mock_data "aws_caller_identity" { defaults = { account_id = "123456789012" } }
  mock_data "aws_partition" { defaults = { partition = "aws", dns_suffix = "amazonaws.com" } }
  mock_data "aws_region" { defaults = { name = "ap-northeast-2", region = "ap-northeast-2" } }
  mock_data "aws_iam_policy_document" { defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" } }
  mock_data "aws_ami" { defaults = { id = "ami-0123456789abcdef0", tags = { Role = "bastion" } } }
}
mock_provider "aws" { alias = "us_east_1" }
mock_provider "random" {}

variables {
  bastion_ami_id            = "ami-0123456789abcdef0"
  vpc_cidr                  = "10.1.0.0/16"
  private_app_subnet_cidrs  = ["10.1.10.0/24", "10.1.11.0/24", "10.1.12.0/24"]
  private_data_subnet_cidrs = ["10.1.20.0/24", "10.1.21.0/24", "10.1.22.0/24"]
}

run "dev_foundation_has_independent_data_and_no_cluster_dependencies" {
  command = plan
  assert {
    condition = (
      output.xray_bucket == "emr-platform-dev-xray-123456789012" &&
      output.backup_selection_tag.value == "dev" &&
      output.data_topology.rds_multi_az == false &&
      output.data_topology.redis_nodes == 1 &&
      output.data_topology.mq_deployment_mode == "SINGLE_INSTANCE" &&
      output.data_topology.mq_subnet_count == 1 &&
      output.karpenter_controller_role_arn == null &&
      output.cloudfront_domain_name == null &&
      length(output.s3_service_accounts) == 0
    )
    error_message = "Dev must have its own complete data stack, a distinct backup tag and a cluster-independent first plan."
  }
}

run "dev_forwards_reconciled_database_inputs" {
  command = plan
  variables {
    rds_engine_version         = "8.0.43"
    rds_parameter_group_family = "mysql8.0"
    rds_db_name                = "devintegration"
  }
  assert {
    condition     = module.data.rds_db_name == "devintegration" && !output.data_topology.rds_multi_az
    error_message = "Dev must forward explicit family and database inputs while preserving its Single-AZ topology."
  }
}
