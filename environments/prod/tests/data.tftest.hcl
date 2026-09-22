mock_provider "aws" {
  mock_data "aws_caller_identity" { defaults = { account_id = "123456789012" } }
  mock_data "aws_partition" { defaults = { partition = "aws", dns_suffix = "amazonaws.com" } }
  mock_data "aws_region" { defaults = { name = "ap-northeast-2", region = "ap-northeast-2" } }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
}
mock_provider "random" {}

run "external_replication_enables_row_binlogs_without_replacing_database" {
  command = plan
  module { source = "../../modules/30-data" }
  variables { enable_external_replication = true }
  assert {
    condition     = anytrue([for p in aws_db_parameter_group.main.parameter : p.name == "binlog_format" && p.value == "ROW" && p.apply_method == "immediate"]) && aws_db_instance.main.backup_retention_period > 0 && !aws_db_instance.main.publicly_accessible
    error_message = "Private external replication requires ROW binlogs and retained backups."
  }
}

run "external_replication_rejects_disabled_binlogs" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    enable_external_replication = true
    rds_backup_retention_days   = 0
  }
  expect_failures = [var.enable_external_replication]
}

run "failback_target_prepares_dms_secret_without_secret_value" {
  command = plan
  module { source = "../../modules/30-data" }
  variables { enable_failback_target = true }
  assert {
    condition = (
      one(aws_secretsmanager_secret.dms_failback_target).name == "emr-test/failback/dms-target" &&
      anytrue([for p in aws_db_parameter_group.main.parameter : p.name == "local_infile" && p.value == "1"])
    )
    error_message = "Failback preparation must create only secret metadata and enable the RDS target parameter."
  }
}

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

run "main_reconciliation_preserves_deployed_identity_and_defaults" {
  command = plan
  module { source = "../../modules/30-data" }
  assert {
    condition = (
      aws_db_subnet_group.main.name == "emr-test-rds" &&
      aws_db_parameter_group.main.name == "emr-test-rds-mysql84" &&
      aws_db_parameter_group.main.family == "mysql8.4" &&
      aws_db_instance.main.engine_version == "8.4" &&
      aws_db_instance.main.username == "emr_admin" &&
      aws_db_instance.main.db_name == "bitcomputer" &&
      var.rds_master_user_secret_kms_key_id == null &&
      aws_elasticache_subnet_group.main.name == "emr-test-redis" &&
      aws_elasticache_replication_group.main.num_cache_clusters == 2 &&
      !aws_elasticache_replication_group.main.transit_encryption_enabled &&
      aws_mq_broker.main.broker_name == "emr-test-mq" &&
      aws_backup_vault.main.name == "emr-test" &&
      aws_backup_plan.main.name == "emr-test-backup-plan" &&
      aws_iam_role.backup.name == "emr-test-backup" &&
      one(aws_backup_plan.main.rule).lifecycle[0].delete_after == 7 &&
      one(aws_s3_bucket_lifecycle_configuration.logs.rule).expiration[0].days == 90 &&
      one(aws_s3_bucket_lifecycle_configuration.xray.rule).noncurrent_version_expiration[0].noncurrent_days == 30
    )
    error_message = "Merging main must preserve the selected branch's names, encryption, topology and retention defaults."
  }
}

run "main_explicit_database_and_efs_interfaces_are_connected" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    vpc_id                            = null
    rds_engine_version                = "8.4.11"
    rds_parameter_group_family        = "mysql8.4"
    rds_db_name                       = "integration"
    rds_master_username               = "admin"
    rds_master_user_secret_kms_key_id = "arn:aws:kms:ap-northeast-2:123456789012:key/22222222-2222-2222-2222-222222222222"
    efs_performance_mode              = "maxIO"
    efs_throughput_mode               = "bursting"
  }
  assert {
    condition = (
      aws_db_instance.main.engine_version == "8.4.11" &&
      aws_db_parameter_group.main.family == "mysql8.4" &&
      aws_db_instance.main.db_name == "integration" &&
      aws_db_instance.main.username == "admin" &&
      aws_db_instance.main.kms_key_id == var.rds_kms_key_arn &&
      aws_db_instance.main.master_user_secret_kms_key_id == var.rds_master_user_secret_kms_key_id &&
      aws_efs_file_system.main.performance_mode == "maxIO" &&
      aws_efs_file_system.main.throughput_mode == "bursting" &&
      aws_elasticache_replication_group.main.auto_minor_version_upgrade &&
      !aws_elasticache_replication_group.main.apply_immediately
    )
    error_message = "Main's compatible inputs must configure resources without a required legacy VPC input."
  }
}

run "main_output_aliases_preserve_existing_consumer_shapes" {
  command = plan
  module { source = "../../modules/30-data" }
  override_resource {
    target          = aws_db_instance.main
    override_during = plan
    values = {
      endpoint           = "db.example:3306"
      master_user_secret = [{ secret_arn = "arn:aws:secretsmanager:ap-northeast-2:123456789012:secret:rds-example-ABCDEF", kms_key_id = "example", secret_status = "active" }]
    }
  }
  override_resource {
    target          = aws_efs_file_system.main
    override_during = plan
    values          = { dns_name = "fs-example.efs.ap-northeast-2.amazonaws.com" }
  }
  override_resource {
    target          = aws_s3_bucket.logs
    override_during = plan
    values          = { arn = "arn:aws:s3:::emr-test-logs-123456789012", bucket_domain_name = "emr-test-logs-123456789012.s3.amazonaws.com" }
  }
  override_resource {
    target          = aws_s3_bucket.xray
    override_during = plan
    values          = { arn = "arn:aws:s3:::emr-test-xray-123456789012" }
  }
  override_resource {
    target          = aws_elasticache_replication_group.main
    override_during = plan
    values          = { id = "emr-test-redis" }
  }
  override_resource {
    target          = aws_mq_broker.main
    override_during = plan
    values          = { instances = [{ endpoints = ["amqps://mq.example:5671"], console_url = "https://mq.example" }] }
  }
  override_resource {
    target          = aws_secretsmanager_secret.mq
    override_during = plan
    values          = { arn = "arn:aws:secretsmanager:ap-northeast-2:123456789012:secret:emr-test-mq-ABCDEF" }
  }
  override_resource {
    target          = aws_backup_plan.main
    override_during = plan
    values          = { arn = "arn:aws:backup:ap-northeast-2:123456789012:backup-plan:test-plan" }
  }
  assert {
    condition = (
      output.rds_endpoint == "db.example:3306" &&
      output.rds_db_name == "bitcomputer" &&
      output.rds_kms_key_arn == var.rds_kms_key_arn &&
      output.efs_dns_name == "fs-example.efs.ap-northeast-2.amazonaws.com" &&
      output.s3_logs_bucket_id == output.logs_bucket &&
      output.s3_logs_bucket_arn == output.logs_bucket_arn &&
      output.s3_logs_bucket_domain_name == "emr-test-logs-123456789012.s3.amazonaws.com" &&
      output.s3_xray_bucket_id == output.xray_bucket &&
      output.s3_xray_bucket_arn == output.xray_bucket_arn &&
      output.redis_replication_group_id == "emr-test-redis" &&
      output.mq_amqp_endpoints[0][0] == "amqps://mq.example:5671" &&
      output.mq_amqps_endpoint == "mq.example" &&
      output.mq_master_secret_arn == output.mq_secret_arn &&
      output.backup_plan_arn == "arn:aws:backup:ap-northeast-2:123456789012:backup-plan:test-plan"
    )
    error_message = "New main aliases must preserve meanings and nested MQ endpoint lists without changing established handoff outputs."
  }
}

run "engine_family_mismatch_is_rejected" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    rds_engine_version         = "8.4.11"
    rds_parameter_group_family = "mysql8.0"
  }
  expect_failures = [var.rds_parameter_group_family]
}

run "rabbitmq_42_rejects_incompatible_instance_family" {
  command = plan
  module { source = "../../modules/30-data" }
  variables { mq_instance_type = "mq.t3.micro" }
  expect_failures = [var.mq_instance_type]
}

run "efs_rejects_provisioned_mode_without_throughput_configuration" {
  command = plan
  module { source = "../../modules/30-data" }
  variables { efs_throughput_mode = "provisioned" }
  expect_failures = [var.efs_throughput_mode]
}

run "efs_maxio_rejects_elastic_throughput" {
  command = plan
  module { source = "../../modules/30-data" }
  variables { efs_performance_mode = "maxIO" }
  expect_failures = [var.efs_performance_mode]
}

run "observability_sources_stay_off_and_keep_the_live_bucket_policy" {
  command = plan
  module { source = "../../modules/30-data" }
  override_resource {
    target          = aws_s3_bucket.logs
    override_during = plan
    values          = { arn = "arn:aws:s3:::emr-test-logs-123456789012" }
  }
  assert {
    condition = (
      length(aws_cloudtrail.management) == 0 &&
      length(aws_cloudwatch_log_group.cloudtrail) == 0 &&
      length(aws_cloudwatch_log_group.redis_slow) == 0 &&
      length(aws_elasticache_replication_group.main.log_delivery_configuration) == 0 &&
      !aws_elasticache_replication_group.main.apply_immediately &&
      [for s in jsondecode(aws_s3_bucket_policy.logs.policy).Statement : s.Sid] == ["ALBLogDelivery", "AWSLogDeliveryAclCheck", "AWSLogDeliveryWrite"] &&
      output.cloudtrail_log_group_name == null &&
      output.redis_slow_log_group_name == null
    )
    error_message = "With flags off the trail, Redis log delivery and bucket policy must plan exactly as deployed."
  }
}

run "cloudtrail_writes_only_under_its_prefix_for_this_trail" {
  command = plan
  module { source = "../../modules/30-data" }
  variables { enable_cloudtrail = true }
  override_resource {
    target          = aws_s3_bucket.logs
    override_during = plan
    values          = { arn = "arn:aws:s3:::emr-test-logs-123456789012", id = "emr-test-logs-123456789012" }
  }
  assert {
    condition = (
      aws_cloudtrail.management[0].name == "emr-test-management" &&
      aws_cloudtrail.management[0].s3_key_prefix == "cloudtrail" &&
      aws_cloudtrail.management[0].is_multi_region_trail &&
      aws_cloudtrail.management[0].enable_log_file_validation &&
      one(aws_cloudtrail.management[0].event_selector).include_management_events &&
      length(one(aws_cloudtrail.management[0].event_selector).data_resource) == 0 &&
      output.cloudtrail_log_group_name == "/aws/cloudtrail/emr-test-management"
    )
    error_message = "The trail must record management events from every region into its own prefix and log group."
  }
  assert {
    condition = (
      length(jsondecode(aws_s3_bucket_policy.logs.policy).Statement) == 5 &&
      jsondecode(aws_s3_bucket_policy.logs.policy).Statement[4].Resource == "arn:aws:s3:::emr-test-logs-123456789012/cloudtrail/AWSLogs/123456789012/*" &&
      jsondecode(aws_s3_bucket_policy.logs.policy).Statement[4].Condition.StringEquals["aws:SourceArn"] == "arn:aws:cloudtrail:ap-northeast-2:123456789012:trail/emr-test-management" &&
      jsondecode(aws_s3_bucket_policy.logs.policy).Statement[3].Condition.StringEquals["aws:SourceArn"] == "arn:aws:cloudtrail:ap-northeast-2:123456789012:trail/emr-test-management"
    )
    error_message = "Only this trail may write, and only under cloudtrail/AWSLogs/<account>/."
  }
}

run "redis_slow_log_is_delivered_as_json_to_cloudwatch" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    enable_redis_slow_log   = true
    redis_apply_immediately = true
  }
  assert {
    condition = (
      length(aws_elasticache_replication_group.main.log_delivery_configuration) == 1 &&
      one(aws_elasticache_replication_group.main.log_delivery_configuration).log_type == "slow-log" &&
      one(aws_elasticache_replication_group.main.log_delivery_configuration).destination_type == "cloudwatch-logs" &&
      one(aws_elasticache_replication_group.main.log_delivery_configuration).log_format == "json" &&
      one(aws_elasticache_replication_group.main.log_delivery_configuration).destination == "/aws/vendedlogs/elasticache/emr-test-redis/slow-log" &&
      aws_elasticache_replication_group.main.apply_immediately &&
      aws_elasticache_replication_group.main.replication_group_id == "emr-test-redis"
    )
    error_message = "Slow-log must reach its vended log group without renaming the live replication group."
  }
}

run "redis_eviction_order_protects_the_logout_blacklist" {
  command = plan
  module { source = "../../modules/30-data" }

  assert {
    condition = (
      aws_elasticache_parameter_group.main.name == "emr-test-redis7" &&
      aws_elasticache_parameter_group.main.family == "redis7" &&
      aws_elasticache_replication_group.main.parameter_group_name == aws_elasticache_parameter_group.main.name
    )
    error_message = "The replication group must use this module's redis7 parameter group, not the engine default."
  }
  assert {
    condition = contains(
      [for p in aws_elasticache_parameter_group.main.parameter : "${p.name}=${p.value}"],
      "maxmemory-policy=volatile-ttl"
    )
    error_message = "Eviction must take the shortest TTL first so read caches go before the logout blacklist."
  }
  assert {
    condition     = length(aws_elasticache_parameter_group.main.parameter) == 1
    error_message = "Only maxmemory-policy may deviate; reserved-memory-percent and the rest stay at the family defaults."
  }
}

run "redis_eviction_policy_rejects_values_the_engine_does_not_accept" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    redis_maxmemory_policy = "volatile-lfu-ish"
  }
  expect_failures = [var.redis_maxmemory_policy]
}
