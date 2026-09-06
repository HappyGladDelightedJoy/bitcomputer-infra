mock_provider "aws" {
  mock_data "aws_caller_identity" { defaults = { account_id = "123456789012" } }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
}
mock_provider "random" {}

run "each_data_service_receives_its_own_security_group" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    name_prefix                   = "emr-test"
    common_tags                   = { Environment = "test" }
    vpc_id                        = "vpc-0123456789abcdef0"
    private_data_subnet_ids       = ["subnet-11111111", "subnet-22222222", "subnet-33333333"]
    rds_security_group_id         = "sg-11111111"
    elasticache_security_group_id = "sg-22222222"
    amazonmq_security_group_id    = "sg-33333333"
    efs_security_group_id         = "sg-44444444"
    rds_kms_key_arn               = "arn:aws:kms:ap-northeast-2:123456789012:key/11111111-1111-1111-1111-111111111111"
  }
  assert {
    condition = (
      aws_db_instance.main.vpc_security_group_ids == toset(["sg-11111111"]) &&
      aws_elasticache_replication_group.main.security_group_ids == toset(["sg-22222222"]) &&
      aws_mq_broker.main.security_groups == toset(["sg-33333333"]) &&
      alltrue([for target in aws_efs_mount_target.main : target.security_groups == toset(["sg-44444444"])])
    )
    error_message = "RDS, Redis, MQ and EFS must not accidentally share one service's security group."
  }
  assert {
    condition = (
      length(aws_efs_mount_target.main) == 3 &&
      aws_efs_mount_target.main["0"].subnet_id == "subnet-11111111" &&
      aws_efs_mount_target.main["1"].subnet_id == "subnet-22222222" &&
      aws_efs_mount_target.main["2"].subnet_id == "subnet-33333333"
    )
    error_message = "Each data subnet must have its own EFS mount target."
  }
}
