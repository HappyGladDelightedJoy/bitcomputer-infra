#   - mq.t3.micro 금지: 지원 종료 2026-10-01, 클러스터 미지원
#   - streams 사용 금지: AmazonMQ 미지원, 데이터 손실 위험 - 일반 큐만 사용
#   - 컨슈머 예산 <= 하트비트 x 2 (기본 60s x 2 = 120s): 앱 환경변수 규칙

locals {
  mq_host = split(":", replace(aws_mq_broker.main.instances[0].endpoints[0], "amqps://", ""))[0]
}

# 관리자 비밀번호는 random_password로 생성해 브로커에 전달하고,
# 접속 정보를 Secrets Manager에 저장한다.
# 비밀번호는 Terraform state에도 저장되므로 state 접근 권한을 제한해야 한다.
# 이후 비밀번호 변경은 브로커 사용자와 시크릿의 동기화를 검토한 뒤 수행한다.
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
  broker_name = "${var.name_prefix}-rabbitmq"

  engine_type                = "RabbitMQ"
  engine_version             = var.mq_engine_version
  host_instance_type         = var.mq_instance_type
  auto_minor_version_upgrade = true

  # 배포 모드
  deployment_mode = var.mq_deployment_mode

  # CLUSTER_MULTI_AZ는 노드 3개를 서로 다른 AZ에 두므로 Subnet 3개가 필요하고,
  # SINGLE_INSTANCE는 노드가 하나라 Subnet도 하나만 쓴다.
  subnet_ids          = var.mq_deployment_mode == "CLUSTER_MULTI_AZ" ? var.private_data_subnet_ids : [var.private_data_subnet_ids[0]]
  security_groups     = [var.amazonmq_security_group_id]
  publicly_accessible = false

  # 인증 방식
  # simple = 브로커 내부 사용자. LDAP 필요 시 ldap_server_metadata + "ldap"
  authentication_strategy = "simple"

  user {
    username = var.mq_username
    password = random_password.mq.result
  }

  # 저장 데이터 암호화 (EBS 볼륨)
  # RabbitMQ 4.2 클러스터는 streams를 지원하지 않으므로 우리는 일반 큐만 쓴다
  # (design doc 참고). 이 브로커는 그 위에서 도는 일반 큐 워크로드 전용이다.
  encryption_options {
    use_aws_owned_key = true
  }


  logs {
    general = true
    # audit 는 ActiveMQ 전용이라 여기서 지정 불가 (지정 시 apply 실패)
  }

  maintenance_window_start_time {
    day_of_week = "MONDAY"
    time_of_day = "17:00"
    time_zone   = "UTC"
  }

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-rabbitmq"
  })

  lifecycle {
    prevent_destroy = true
  }
}
