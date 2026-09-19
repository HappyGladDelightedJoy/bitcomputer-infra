output "alarm_topic_arn" {
  description = "서울 관측 경보 SNS 토픽 ARN. 30-data 경보의 알림 대상으로도 쓴다. 비활성 시 null"
  value       = try(data.aws_sns_topic.alarms["primary"].arn, null)
}

output "alarm_topic_arns" {
  description = "리전 역할(primary·us_east_1)별 경보 SNS 토픽 ARN. 비활성 시 null"
  value       = local.enabled ? { for key, topic in data.aws_sns_topic.alarms : key => topic.arn } : null
}

output "datadog_integration_role_arn" {
  description = "Datadog AWS 통합 페이지에 넣을 역할 ARN. External ID 가 없거나 비활성 시 null"
  value       = one(aws_iam_role.datadog_integration[*].arn)
}

output "datadog_secret_name" {
  description = "gateway ExternalSecret 이 읽는 Datadog API 키 시크릿 이름. 비활성 시 null"
  value       = one(data.aws_secretsmanager_secret.datadog[*].name)
}

output "observability_db_secret_name" {
  description = "sqlquery 리시버 ExternalSecret 이 읽는 DB 읽기 계정 시크릿 이름. 비활성 시 null"
  value       = one(data.aws_secretsmanager_secret.observability_db[*].name)
}

output "firehose_secret_arns" {
  description = "리전 역할별 Firehose API 키 시크릿 ARN. 값을 손으로 넣을 대상. 비활성 시 null"
  value       = local.enabled ? { for key, secret in data.aws_secretsmanager_secret.firehose : key => secret.arn } : null
}

output "metric_stream_names" {
  description = "리전 역할별 CloudWatch Metric Stream 이름. 비활성 시 null"
  value       = local.enabled ? { for key, stream in aws_cloudwatch_metric_stream.datadog : key => stream.name } : null
}

output "log_metric_names" {
  description = "EMR/Logs 네임스페이스에 만든 지표 이름. 비활성 시 빈 목록"
  value       = sort([for key, filter in local.log_metric_filters : filter.metric])
}
