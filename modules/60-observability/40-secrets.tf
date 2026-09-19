# 시크릿은 철거해도 남는다(bootstrap 과 같은 수명). 값을 손으로 넣는 시크릿이라
# 구축마다 새로 만들면 키를 매번 다시 넣어야 했다. 여기서는 이름으로 읽기만 한다.
# 처음 한 번 만드는 법: 런북 "빈 계정에서 시작할 때" 의 D(관측 시크릿).

# gateway Collector 의 Datadog exporter 가 ExternalSecret 으로 읽는다. {"api_key": "..."}
data "aws_secretsmanager_secret" "datadog" {
  count = local.enabled ? 1 : 0

  name = "${var.secret_path_prefix}/datadog"
}

# cluster Collector 의 sql_query 리시버가 쓰는 MySQL 읽기 전용 계정. {"username": "...", "password": "..."}
data "aws_secretsmanager_secret" "observability_db" {
  count = local.enabled ? 1 : 0

  name = "${var.secret_path_prefix}/observability-db"
}

# Firehose 는 같은 리전의 시크릿만 읽는다(SecretsManagerConfiguration.SecretARN).
# 그래서 리전마다 하나씩 둔다. 형식은 Firehose 가 정한 {"api_key": "..."}.
data "aws_secretsmanager_secret" "firehose" {
  for_each = local.delivery_regions

  region = each.value.region
  name   = "${var.secret_path_prefix}/datadog-firehose"
}
