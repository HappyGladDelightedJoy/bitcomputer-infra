# 값이 없는 시크릿 틀만 만든다. 값은 콘솔이나 CLI 로 손으로 넣는다 -
# Terraform state 와 코드에 키가 남지 않게 secret_version 을 두지 않는다.

# gateway Collector 의 Datadog exporter 가 ExternalSecret 으로 읽는다. {"api_key": "..."}
resource "aws_secretsmanager_secret" "datadog" {
  # 값은 손으로 넣는 껍데기라 복구 대기가 의미 없다. 기본 30일을 두면 철거 뒤
  # 재구축 apply 가 "scheduled for deletion" 으로 막힌다(MQ 시크릿과 같은 함정).
  recovery_window_in_days = 0

  count = local.enabled ? 1 : 0

  name        = "${var.secret_path_prefix}/datadog"
  description = "Datadog API key for the OpenTelemetry gateway. JSON {\"api_key\": \"...\"}, entered by hand"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-datadog"
  })
}

# cluster Collector 의 sql_query 리시버가 쓰는 MySQL 읽기 전용 계정. {"username": "...", "password": "..."}
resource "aws_secretsmanager_secret" "observability_db" {
  # 값은 손으로 넣는 껍데기라 복구 대기가 의미 없다. 기본 30일을 두면 철거 뒤
  # 재구축 apply 가 "scheduled for deletion" 으로 막힌다(MQ 시크릿과 같은 함정).
  recovery_window_in_days = 0

  count = local.enabled ? 1 : 0

  name        = "${var.secret_path_prefix}/observability-db"
  description = "Read-only MySQL account for the OpenTelemetry sqlquery receiver. JSON {\"username\", \"password\"}, entered by hand"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-observability-db"
  })
}

# Firehose 는 같은 리전의 시크릿만 읽는다(SecretsManagerConfiguration.SecretARN).
# 그래서 리전마다 하나씩 둔다. 형식은 Firehose 가 정한 {"api_key": "..."}.
resource "aws_secretsmanager_secret" "firehose" {
  # 값은 손으로 넣는 껍데기라 복구 대기가 의미 없다. 기본 30일을 두면 철거 뒤
  # 재구축 apply 가 "scheduled for deletion" 으로 막힌다(MQ 시크릿과 같은 함정).
  recovery_window_in_days = 0

  for_each = local.delivery_regions

  region      = each.value.region
  name        = "${var.secret_path_prefix}/datadog-firehose"
  description = "Datadog API key for the CloudWatch metric stream Firehose. JSON {\"api_key\": \"...\"}, entered by hand"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-datadog-firehose"
  })
}
