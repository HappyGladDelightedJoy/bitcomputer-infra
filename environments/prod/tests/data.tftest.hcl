mock_provider "aws" {
  mock_data "aws_caller_identity" { defaults = { account_id = "123456789012" } }
  mock_data "aws_partition" { defaults = { partition = "aws", dns_suffix = "amazonaws.com" } }
  mock_data "aws_region" { defaults = { name = "ap-northeast-2", region = "ap-northeast-2" } }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
}
mock_provider "random" {}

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

run "each_data_service_receives_its_own_security_group" {
  command = plan
  module { source = "../../modules/30-data" }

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
  assert {
    condition     = contains([for p in aws_db_parameter_group.main.parameter : "${p.name}=${p.value}"], "log_output=FILE")
    error_message = "RDS slow queries must be written to FILE so CloudWatch can export them."
  }
  assert {
    condition     = anytrue([for p in aws_efs_file_system.main.lifecycle_policy : p.transition_to_primary_storage_class == "AFTER_1_ACCESS"])
    error_message = "An accessed IA file must return to EFS Standard."
  }
  assert {
    condition     = length(aws_backup_selection.main.selection_tag) == 0
    error_message = "Explicit RDS/EFS targets must not be mixed with the EBS tag selection."
  }
}


run "data_branch_retention_profile_and_backup_selection_are_connected" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    rds_allocated_storage           = 40
    rds_max_allocated_storage       = 200
    rds_log_retention_days          = 60
    rds_backup_window               = "16:00-17:00"
    logs_expiration_days            = 365
    logs_glacier_transition_days    = 90
    xray_noncurrent_expiration_days = 90
    backup_retention_days           = 30
    backup_schedule                 = "cron(0 4 * * ? *)"
    backup_start_window             = 120
    backup_completion_window        = 240
    backup_selection_tag_value      = "dev"
    enable_data_alarms              = true
    data_alarm_actions              = ["arn:aws:sns:ap-northeast-2:123456789012:ops"]
  }
  assert {
    condition = (
      aws_db_instance.main.allocated_storage == 40 &&
      aws_db_instance.main.max_allocated_storage == 200 &&
      aws_db_instance.main.backup_window == "16:00-17:00" &&
      alltrue([for group in aws_cloudwatch_log_group.rds : group.retention_in_days == 60]) &&
      aws_s3_bucket_versioning.logs.versioning_configuration[0].status == "Enabled" &&
      one(aws_s3_bucket_lifecycle_configuration.logs.rule).expiration[0].days == 365 &&
      anytrue([for t in one(aws_s3_bucket_lifecycle_configuration.logs.rule).transition : t.storage_class == "GLACIER_IR" && t.days == 90]) &&
      one(aws_s3_bucket_lifecycle_configuration.xray.rule).noncurrent_version_expiration[0].noncurrent_days == 90 &&
      length(one(aws_s3_bucket_lifecycle_configuration.xray.rule).expiration) == 0
    )
    error_message = "The extended data policy must change resource settings while keeping current X-ray objects."
  }
  assert {
    condition = (
      one(aws_backup_plan.main.rule).schedule == "cron(0 4 * * ? *)" &&
      one(aws_backup_plan.main.rule).start_window == 120 &&
      one(aws_backup_plan.main.rule).completion_window == 240 &&
      one(aws_backup_plan.main.rule).lifecycle[0].delete_after == 30 &&
      toset(aws_backup_selection.ebs.resources) == toset(["arn:aws:ec2:ap-northeast-2:123456789012:volume/*"]) &&
      anytrue([for c in one(aws_backup_selection.ebs.condition).string_equals : c.key == "aws:ResourceTag/Backup" && c.value == "dev"]) &&
      aws_iam_role.restore.name != aws_iam_role.backup.name &&
      length(aws_cloudwatch_metric_alarm.rds) == 2 &&
      alltrue([for alarm in aws_cloudwatch_metric_alarm.rds : alarm.alarm_actions == toset(["arn:aws:sns:ap-northeast-2:123456789012:ops"])])
    )
    error_message = "Backup must select only tagged volumes and connect schedule, retention, restore role and alarm targets."
  }
}

run "mq_retention_targets_the_existing_broker_log_group" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    mq_log_group_name     = "/aws/amazonmq/broker/b-11111111-1111-1111-1111-111111111111/general"
    mq_log_retention_days = 60
  }
  override_resource {
    target          = aws_mq_broker.main
    override_during = plan
    values = {
      id        = "b-11111111-1111-1111-1111-111111111111"
      instances = [{ endpoints = ["amqps://mq.example:5671"], console_url = "https://mq.example" }]
    }
  }
  assert {
    condition = (
      aws_cloudwatch_log_group.mq_general[0].name == var.mq_log_group_name &&
      aws_cloudwatch_log_group.mq_general[0].retention_in_days == 60 &&
      aws_cloudwatch_log_group.mq_general[0].skip_destroy
    )
    error_message = "Retain service ownership of MQ log creation/deletion while managing imported group retention."
  }
}

run "log_retention_cannot_expire_before_glacier_minimum_storage" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    logs_glacier_transition_days = 90
    logs_expiration_days         = 100
  }
  expect_failures = [var.logs_expiration_days]
}
