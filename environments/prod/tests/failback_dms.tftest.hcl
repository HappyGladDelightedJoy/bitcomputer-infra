mock_provider "aws" {
  mock_data "aws_region" { defaults = { name = "ap-northeast-2", region = "ap-northeast-2" } }
  mock_data "aws_partition" { defaults = { partition = "aws" } }
  mock_data "aws_iam_policy_document" { defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" } }
}

variables {
  enabled                      = true
  name_prefix                  = "emr-platform-prod"
  common_tags                  = { Environment = "prod" }
  vpc_id                       = "vpc-0123456789abcdef0"
  subnet_ids                   = ["subnet-11111111", "subnet-22222222", "subnet-33333333"]
  source_cidrs                 = ["10.90.0.10/32"]
  target_rds_security_group_id = "sg-11111111"
  source_secret_arn            = "arn:aws:secretsmanager:ap-northeast-2:123456789012:secret:gcp-source"
  target_secret_arn            = "arn:aws:secretsmanager:ap-northeast-2:123456789012:secret:rds-target"
}

run "failback_is_private_validated_and_manually_started" {
  command = plan
  module { source = "../../modules/35-dms" }
  assert {
    condition = (
      aws_dms_replication_task.failback[0].migration_type == "full-load-and-cdc" &&
      aws_dms_replication_task.failback[0].start_replication_task == false &&
      aws_dms_replication_instance.failback[0].publicly_accessible == false &&
      aws_iam_role.vpc[0].name == "dms-vpc-role" &&
      endswith(aws_iam_role_policy_attachment.vpc[0].policy_arn, "/AmazonDMSVPCManagementRole") &&
      strcontains(aws_dms_replication_task.failback[0].replication_task_settings, "ROW_LEVEL") &&
      aws_vpc_security_group_egress_rule.cloud_sql["10.90.0.10/32"].to_port == 3306
    )
    error_message = "Failback DMS must stay private, validated and stopped until human approval."
  }
}
