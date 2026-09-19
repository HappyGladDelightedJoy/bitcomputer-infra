mock_provider "aws" {
  mock_data "aws_caller_identity" { defaults = { account_id = "123456789012" } }
  mock_data "aws_partition" { defaults = { partition = "aws" } }
  mock_data "aws_region" { defaults = { region = "ap-northeast-2" } }
  # 토픽은 이름으로 읽기만 하는 자원이라 mock 이 임의 문자열을 arn 에 채우면
  # 알람의 alarm_actions/ok_actions 가 ARN 형식 검증에 걸린다. 고정값을 둔다.
  mock_data "aws_sns_topic" { defaults = { arn = "arn:aws:sns:ap-northeast-2:123456789012:emr-test-observability-alarms" } }
}

variables {
  name_prefix                   = "emr-test"
  common_tags                   = { Environment = "test" }
  cluster_name                  = "emr-test"
  secret_path_prefix            = "emr-test/prod"
  logs_bucket_arn               = "arn:aws:s3:::emr-test-logs-123456789012"
  enable_observability_pipeline = true
  enable_sanitized_edge_logs    = false
}

run "no_forwarding_without_explicit_opt_in" {
  command = plan
  module { source = "../../modules/60-observability" }
  assert {
    condition = (
      length(aws_kinesis_firehose_delivery_stream.edge_logs) == 0 &&
      length(aws_lambda_function.edge_sanitizer) == 0 &&
      length(aws_cloudwatch_log_subscription_filter.sanitized_waf) == 0 &&
      length(aws_cloudwatch_log_delivery.sanitized_cloudfront) == 0
    )
    error_message = "Existing metric pipeline must not implicitly opt in to forwarding logs."
  }
}

run "only_sanitized_summaries_use_the_separate_ap1_logs_intake" {
  command = plan
  module { source = "../../modules/60-observability" }
  variables {
    enable_sanitized_edge_logs           = true
    edge_cloudfront_delivery_source_name = "emr-test-cloudfront"
    edge_waf_log_group_name              = "aws-waf-logs-emr-test"
  }
  assert {
    condition = (
      jsondecode(aws_iam_role.waf_logs_subscription[0].assume_role_policy).Statement[0].Principal.Service == "logs.amazonaws.com" &&
      jsondecode(aws_iam_role.waf_logs_subscription[0].assume_role_policy).Statement[0].Condition.StringEquals["aws:SourceAccount"] == "123456789012" &&
      toset(jsondecode(aws_iam_role.waf_logs_subscription[0].assume_role_policy).Statement[0].Condition.ArnLike["aws:SourceArn"]) == toset([
        "arn:aws:logs:us-east-1:123456789012:log-group:aws-waf-logs-emr-test",
        "arn:aws:logs:us-east-1:123456789012:log-group:aws-waf-logs-emr-test:*"
      ])
    )
    error_message = "Only CloudWatch Logs in the same account and the two ARN forms of the selected WAF log group may assume the delivery role."
  }
  assert {
    condition = alltrue([
      for stream in aws_kinesis_firehose_delivery_stream.edge_logs :
      lookup({ for attr in stream.http_endpoint_configuration[0].request_configuration[0].common_attributes : attr.name => attr.value }, "env", "") == var.common_tags.Environment
    ])
    error_message = "Every log stream must carry the explicit Environment as Datadog env, not only an AWS resource tag."
  }
  assert {
    condition = length(aws_kinesis_firehose_delivery_stream.edge_logs) == 2 && alltrue([
      for stream in aws_kinesis_firehose_delivery_stream.edge_logs : (
        stream.region == "us-east-1" &&
        stream.http_endpoint_configuration[0].url == "https://aws-kinesis-http-intake.logs.ap1.datadoghq.com/api/v2/logs?dd-protocol=aws-kinesis-firehose" &&
        stream.http_endpoint_configuration[0].buffering_size == 2 &&
        stream.http_endpoint_configuration[0].secrets_manager_configuration[0].enabled &&
        stream.http_endpoint_configuration[0].access_key == null &&
        stream.http_endpoint_configuration[0].processing_configuration[0].enabled &&
        stream.http_endpoint_configuration[0].processing_configuration[0].processors[0].type == "Lambda" &&
        stream.http_endpoint_configuration[0].s3_backup_mode == "FailedDataOnly"
      )
    ])
    error_message = "Every edge log stream must use a secret and a mandatory Lambda transform before AP1 log intake."
  }
  assert {
    condition = (
      aws_cloudwatch_log_delivery.sanitized_cloudfront[0].delivery_source_name == "emr-test-cloudfront" &&
      toset(aws_cloudwatch_log_delivery.sanitized_cloudfront[0].record_fields) == toset(["date", "time", "cs-method", "sc-status", "time-taken"]) &&
      aws_cloudwatch_log_subscription_filter.sanitized_waf[0].log_group_name == "aws-waf-logs-emr-test" &&
      alltrue([for function in aws_lambda_function.edge_sanitizer : length(function.vpc_config) == 0]) &&
      length(aws_kinesis_firehose_delivery_stream.datadog) == 2
    )
    error_message = "Reuse sources, omit sensitive CF fields, avoid VPC/NAT changes, and retain both metrics streams."
  }
}
