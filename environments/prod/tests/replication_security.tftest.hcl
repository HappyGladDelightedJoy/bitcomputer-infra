mock_provider "aws" {
  mock_data "aws_caller_identity" { defaults = { account_id = "123456789012" } }
  mock_data "aws_partition" { defaults = { partition = "aws", dns_suffix = "amazonaws.com" } }
  mock_data "aws_iam_policy_document" { defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" } }
}
mock_provider "aws" { alias = "us_east_1" }
variables {
  name_prefix                    = "emr-test"
  common_tags                    = {}
  vpc_id                         = "vpc-0123456789abcdef0"
  vpc_cidr                       = "10.0.0.0/16"
  private_app_subnet_cidrs       = ["10.0.10.0/24", "10.0.11.0/24", "10.0.12.0/24"]
  vpc_endpoint_security_group_id = "sg-0123456789abcdef0"
  eks_cluster_name               = "emr-test"
  rds_replication_cidrs          = ["10.90.0.0/16"]
  efs_failback_cidrs             = ["10.91.0.10/32"]
}
run "replication_opens_only_mysql_without_expanding_app_subnets" {
  command = plan
  module { source = "../../modules/20-security" }
  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }
  override_resource {
    target          = aws_security_group.data["rds"]
    override_during = plan
    values          = { id = "sg-11111111" }
  }
  override_resource {
    target          = aws_security_group.data["efs"]
    override_during = plan
    values          = { id = "sg-22222222" }
  }
  assert {
    condition = (
      length(aws_vpc_security_group_ingress_rule.rds_replication) == 1 &&
      aws_vpc_security_group_ingress_rule.rds_replication["10.90.0.0/16"].security_group_id == "sg-11111111" &&
      aws_vpc_security_group_ingress_rule.rds_replication["10.90.0.0/16"].from_port == 3306 &&
      aws_vpc_security_group_ingress_rule.rds_replication["10.90.0.0/16"].to_port == 3306 &&
      length(aws_vpc_security_group_ingress_rule.data_from_private_app) == 12 &&
      alltrue([for rule in aws_vpc_security_group_ingress_rule.data_from_private_app : rule.cidr_ipv4 != "10.90.0.0/16"])
    )
    error_message = "Replication must not grant GCP access to Redis, MQ or EFS."
  }
  assert {
    condition = (
      length(aws_vpc_security_group_ingress_rule.efs_failback) == 1 &&
      aws_vpc_security_group_ingress_rule.efs_failback["10.91.0.10/32"].from_port == 2049 &&
      aws_vpc_security_group_ingress_rule.efs_failback["10.91.0.10/32"].security_group_id == "sg-22222222"
    )
    error_message = "File failback must open only EFS NFS and remain separate from RDS replication."
  }
}
