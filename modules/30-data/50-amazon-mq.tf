locals {
  # aws_mq_broker의 endpoints는 "amqps://host:5671" 형태 URI를 담고 있어
  # 스킴과 포트를 떼어낸 host만 뽑아 시크릿·출력에 쓴다.
  mq_host = split(":", replace(aws_mq_broker.main.instances[0].endpoints[0], "amqps://", ""))[0]
}

# AmazonMQ 관리자 비밀번호. 코드·tfvars에 평문을 두지 않고 여기서만 생성해
# Secrets Manager로 보낸다.
#
# 특수문자를 뺀다 — RabbitMQ 사용자명·비밀번호가 AMQP 접속 URL
# (amqps://user:pass@host:5671)에 그대로 들어가는데, 특수문자가 섞이면 URL
# 인코딩을 신경 써야 하고 잘못 다루면 접속 실패로 이어진다.
resource "random_password" "mq" {
  length  = 24
  special = false
}

# 브로커를 먼저 만들고 나서 host를 채운 시크릿 버전을 쓴다.
# 시크릿이 브로커 endpoint를 필요로 하고 브로커는 시크릿을 참조하지 않으므로
# 순환 참조가 생기지 않는다.
resource "aws_secretsmanager_secret" "mq" {
  name = "${var.name_prefix}/amazonmq"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-amazonmq"
  })
}

resource "aws_secretsmanager_secret_version" "mq" {
  secret_id = aws_secretsmanager_secret.mq.id

  secret_string = jsonencode({
    username = var.mq_username
    password = random_password.mq.result
    host     = local.mq_host
  })
}

resource "aws_mq_broker" "main" {
  broker_name = "${var.name_prefix}-mq"

  engine_type        = "RabbitMQ"
  engine_version     = var.mq_engine_version
  host_instance_type = var.mq_instance_type
  deployment_mode    = var.mq_deployment_mode

  # CLUSTER_MULTI_AZ는 노드 3개를 서로 다른 AZ에 두므로 Subnet 3개가 필요하고,
  # SINGLE_INSTANCE는 노드가 하나라 Subnet도 하나만 쓴다.
  subnet_ids = var.mq_deployment_mode == "CLUSTER_MULTI_AZ" ? var.private_data_subnet_ids : [var.private_data_subnet_ids[0]]

  security_groups = [var.amazonmq_security_group_id]

  publicly_accessible        = false
  authentication_strategy    = "simple"
  auto_minor_version_upgrade = true

  user {
    username = var.mq_username
    password = random_password.mq.result
  }

  logs {
    general = true
  }

  # RabbitMQ 4.2 클러스터는 streams를 지원하지 않으므로 우리는 일반 큐만 쓴다
  # (design doc 참고). 이 브로커는 그 위에서 도는 일반 큐 워크로드 전용이다.
  encryption_options {
    use_aws_owned_key = true
  }

  maintenance_window_start_time {
    day_of_week = "MONDAY"
    time_of_day = "17:00"
    time_zone   = "UTC"
  }

  lifecycle {
    prevent_destroy = true
  }

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-mq"
  })
}
