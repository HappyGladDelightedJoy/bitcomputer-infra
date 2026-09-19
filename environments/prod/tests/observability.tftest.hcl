mock_provider "aws" {
  mock_data "aws_caller_identity" { defaults = { account_id = "123456789012" } }
  mock_data "aws_partition" { defaults = { partition = "aws" } }
  mock_data "aws_region" { defaults = { region = "ap-northeast-2" } }
  mock_data "aws_cloudwatch_log_group" { defaults = { name = "/aws/eks/emr-test/cluster" } }
  # 토픽은 이름으로 읽기만 하는 자원이라 mock 이 임의 문자열을 arn 에 채우면
  # 알람의 alarm_actions/ok_actions 가 ARN 형식 검증에 걸린다. 고정값을 둔다.
  mock_data "aws_sns_topic" { defaults = { arn = "arn:aws:sns:ap-northeast-2:123456789012:emr-test-observability-alarms" } }
}

variables {
  name_prefix        = "emr-test"
  common_tags        = { Environment = "test" }
  cluster_name       = "emr-test"
  secret_path_prefix = "emr-test/prod"
  logs_bucket_arn    = "arn:aws:s3:::emr-test-logs-123456789012"
}

run "flags_off_create_and_read_nothing" {
  command = plan
  module { source = "../../modules/60-observability" }
  variables {
    log_group_names = { rds_error = "/aws/rds/instance/emr-test-rds/error" }
  }
  assert {
    condition = (
      length(aws_cloudwatch_metric_stream.datadog) == 0 &&
      length(aws_kinesis_firehose_delivery_stream.datadog) == 0 &&
      length(aws_cloudwatch_log_metric_filter.this) == 0 &&
      length(aws_cloudwatch_query_definition.this) == 0 &&
      length(data.aws_secretsmanager_secret.firehose) == 0 &&
      length(data.aws_secretsmanager_secret.datadog) == 0 &&
      length(data.aws_sns_topic.alarms) == 0 &&
      length(aws_iam_role.datadog_integration) == 0 &&
      length(aws_iam_role_policy.datadog_notify) == 0 &&
      length(data.aws_caller_identity.current) == 0 &&
      length(data.aws_cloudwatch_log_group.eks_cluster) == 0 &&
      output.alarm_topic_arn == null && output.metric_stream_names == null
    )
    error_message = "With the pipeline flag off the module must not create or read anything."
  }
}

run "pipeline_streams_both_regions_to_datadog_ap1" {
  command = plan
  module { source = "../../modules/60-observability" }
  variables {
    enable_observability_pipeline = true
  }
  assert {
    condition = (
      aws_cloudwatch_metric_stream.datadog["primary"].region == "ap-northeast-2" &&
      aws_cloudwatch_metric_stream.datadog["us_east_1"].region == "us-east-1" &&
      alltrue([for s in aws_cloudwatch_metric_stream.datadog : s.output_format == "opentelemetry1.0"]) &&
      toset([for f in aws_cloudwatch_metric_stream.datadog["us_east_1"].include_filter : f.namespace]) == toset(["AWS/CloudFront", "AWS/WAFV2"]) &&
      contains([for f in aws_cloudwatch_metric_stream.datadog["primary"].include_filter : f.namespace], "EMR/Logs")
    )
    error_message = "Seoul and us-east-1 must each stream their namespaces in OpenTelemetry 1.0."
  }
  assert {
    condition = alltrue([for key, stream in aws_kinesis_firehose_delivery_stream.datadog : (
      stream.region == data.aws_secretsmanager_secret.firehose[key].region &&
      stream.http_endpoint_configuration[0].url == "https://awsmetrics-intake.ap1.datadoghq.com/api/v2/awsmetrics?dd-protocol=aws-kinesis-firehose" &&
      stream.http_endpoint_configuration[0].secrets_manager_configuration[0].enabled &&
      stream.http_endpoint_configuration[0].access_key == null &&
      stream.http_endpoint_configuration[0].s3_backup_mode == "FailedDataOnly" &&
      stream.http_endpoint_configuration[0].request_configuration[0].content_encoding == "GZIP" &&
      stream.http_endpoint_configuration[0].s3_configuration[0].bucket_arn == var.logs_bucket_arn &&
      startswith(stream.http_endpoint_configuration[0].s3_configuration[0].prefix, "firehose/")
    )])
    error_message = "Each Firehose must read a same-region secret, send to Datadog AP1 and back up only failures under firehose/."
  }
  assert {
    condition = (
      data.aws_secretsmanager_secret.datadog[0].name == "emr-test/prod/datadog" &&
      data.aws_secretsmanager_secret.observability_db[0].name == "emr-test/prod/observability-db" &&
      length(aws_iam_role.datadog_integration) == 0
    )
    error_message = "Secrets are read by the GitOps names, and no Datadog role exists without an External ID."
  }
  assert {
    condition = alltrue([for key, alarm in aws_cloudwatch_metric_alarm.firehose_delivery_success : (
      alarm.region == data.aws_sns_topic.alarms[key].region &&
      alarm.region == aws_kinesis_firehose_delivery_stream.datadog[key].region &&
      alarm.statistic == "Minimum" &&
      aws_cloudwatch_metric_alarm.firehose_data_freshness[key].region == alarm.region
    )]) && aws_cloudwatch_metric_alarm.firehose_delivery_success["us_east_1"].treat_missing_data == "notBreaching"
    error_message = "Delivery alarms must live beside their stream and notify a topic in the same region."
  }
}

run "datadog_role_trusts_only_ap1_with_the_external_id" {
  command = plan
  module { source = "../../modules/60-observability" }
  variables {
    enable_observability_pipeline = true
    datadog_external_id           = "0123456789abcdef0123456789abcdef"
  }
  assert {
    condition = (
      jsondecode(aws_iam_role.datadog_integration[0].assume_role_policy).Statement[0].Principal.AWS == "arn:aws:iam::417141415827:root" &&
      jsondecode(aws_iam_role.datadog_integration[0].assume_role_policy).Statement[0].Condition.StringEquals["sts:ExternalId"] == "0123456789abcdef0123456789abcdef" &&
      !strcontains(aws_iam_role_policy.datadog_integration[0].policy, "PutSubscriptionFilter") &&
      !strcontains(aws_iam_role_policy.datadog_integration[0].policy, "s3:GetObject")
    )
    error_message = "Only Datadog AP1 with the issued External ID may assume a read-only role."
  }
}

run "datadog_can_publish_only_to_the_primary_alarm_topic" {
  command = plan
  module { source = "../../modules/60-observability" }
  variables {
    enable_observability_pipeline = true
    datadog_external_id           = "0123456789abcdef0123456789abcdef"
  }
  # 토픽은 남겨 두는 자원이라 이름으로 읽는다. mock 이 아무 ARN 이나 만들지 않게 고정한다.
  override_data {
    target = data.aws_sns_topic.alarms["primary"]
    values = { arn = "arn:aws:sns:ap-northeast-2:123456789012:emr-test-observability-alarms" }
  }
  assert {
    condition = (
      length(aws_iam_role_policy.datadog_notify) == 1 &&
      [for s in jsondecode(aws_iam_role_policy.datadog_notify[0].policy).Statement : s.Resource if s.Sid == "PublishAlarms"][0] == data.aws_sns_topic.alarms["primary"].arn &&
      [for s in jsondecode(aws_iam_role_policy.datadog_notify[0].policy).Statement : s.Action if s.Sid == "ListTopics"][0] == ["sns:ListTopics"]
    )
    error_message = "Datadog must publish only to the primary observability alarm topic."
  }
}

run "log_filters_follow_supplied_groups_without_dimensions" {
  command = plan
  module { source = "../../modules/60-observability" }
  variables {
    enable_observability_pipeline = true
    log_group_names = {
      rds_error     = "/aws/rds/instance/emr-test-rds/error"
      rds_slowquery = "/aws/rds/instance/emr-test-rds/slowquery"
    }
  }
  assert {
    condition = (
      toset(keys(aws_cloudwatch_log_metric_filter.this)) == toset(["rds-error", "rds-slowquery"]) &&
      alltrue([for f in aws_cloudwatch_log_metric_filter.this : f.metric_transformation[0].namespace == "EMR/Logs" && f.metric_transformation[0].dimensions == null]) &&
      toset(keys(aws_cloudwatch_query_definition.this)) == toset(["rds-error"]) &&
      length(aws_cloudwatch_metric_alarm.cloudtrail_access_denied) == 0 &&
      length(aws_cloudwatch_metric_alarm.eks_audit_forbidden) == 0
    )
    error_message = "Filters exist only for supplied log groups and publish to EMR/Logs without dimensions."
  }
}

run "every_filter_pattern_fits_the_api_limit" {
  command = plan
  module { source = "../../modules/60-observability" }
  variables {
    enable_observability_pipeline = true
    enable_cluster_log_filters    = true
    log_group_names = {
      cloudtrail    = "/aws/cloudtrail/emr-test"
      vpc_flow      = "/aws/vpc/flow-logs/emr-test"
      rds_error     = "/aws/rds/instance/emr-test-rds/error"
      rds_slowquery = "/aws/rds/instance/emr-test-rds/slowquery"
      mq_general    = "/aws/amazonmq/broker/b-1111/general"
      redis_slow    = "/aws/elasticache/emr-test-redis/slow-log"
    }
  }
  assert {
    condition = (
      length(aws_cloudwatch_log_metric_filter.this) == 12 &&
      alltrue([for f in aws_cloudwatch_log_metric_filter.this : length(f.pattern) <= 1024]) &&
      aws_cloudwatch_log_metric_filter.this["eks-audit-forbidden"].log_group_name == "/aws/eks/emr-test/cluster" &&
      length(aws_cloudwatch_metric_alarm.eks_audit_forbidden) == 1 &&
      length(aws_cloudwatch_metric_alarm.cloudtrail_access_denied) == 1 &&
      length(distinct([for f in aws_cloudwatch_log_metric_filter.this : f.metric_transformation[0].name])) == 12
    )
    error_message = "All twelve filters must fit the 1024 character pattern limit and use distinct metric names."
  }
  # Datadog 통합 역할의 정찰성 AccessDenied 는 세지 않되, sessionIssuer 가 없는
  # 루트·IAM 사용자 이벤트는 계속 세야 한다(NOT EXISTS 가 빠지면 함께 빠진다).
  assert {
    condition = (
      strcontains(aws_cloudwatch_log_metric_filter.this["cloudtrail-access-denied"].pattern, "$.errorCode = \"*AccessDenied*\"") &&
      strcontains(aws_cloudwatch_log_metric_filter.this["cloudtrail-access-denied"].pattern, "sessionIssuer.userName NOT EXISTS") &&
      strcontains(aws_cloudwatch_log_metric_filter.this["cloudtrail-access-denied"].pattern, "sessionIssuer.userName != \"emr-test-datadog-integration\"")
    )
    error_message = "cloudtrail-access-denied must exclude only the Datadog integration role's sessions and keep counting events without a session issuer."
  }
}

run "cluster_filters_require_the_pipeline" {
  command = plan
  module { source = "../../modules/60-observability" }
  variables {
    enable_cluster_log_filters = true
  }
  expect_failures = [var.enable_cluster_log_filters]
}

run "malformed_datadog_external_id_is_refused" {
  command = plan
  module { source = "../../modules/60-observability" }
  variables {
    enable_observability_pipeline = true
    datadog_external_id           = "not an id"
  }
  expect_failures = [var.datadog_external_id]
}
