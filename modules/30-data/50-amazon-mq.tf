#   - mq.t3.micro 금지: 지원 종료 2026-10-01, 클러스터 미지원
#   - streams 사용 금지: AmazonMQ 미지원, 데이터 손실 위험 - 일반 큐만 사용
#   - 컨슈머 예산 <= 하트비트 x 2 (기본 60s x 2 = 120s): 앱 환경변수 규칙

# 이유: AmazonMQ 는 RDS 의 manage_master_user_password 같은 자동 관리 옵션이 없다.
#       Secrets Manager 에 { username, password } JSON 을 미리 저장해두고
#       data source 로 읽어 사용. 관리 지점은 Secrets Manager 로 통일되지만
#       apply 시점에 password 는 state 에 저장되므로 완전 회피는 아님.
#       lifecycle.ignore_changes = [user] 로 이후 로테이션은 무시.

locals {
  mq_host = split(":", replace(aws_mq_broker.main.instances[0].endpoints[0], "amqps://", ""))[0]
}

# CloudWatch 로그 그룹
# 이유: RDS 와 동일. 사전 생성으로 retention 강제.
#       RabbitMQ 는 general 로그만 지원 (audit 은 ActiveMQ 전용)
resource "aws_cloudwatch_log_group" "mq_general" {
  name              = "/aws/amazonmq/broker/${var.name_prefix}-rabbitmq/general"
  retention_in_days = var.mq_log_retention_days

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-rabbitmq-log-general"
  })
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
  broker_name = "${var.name_prefix}-rabbitmq"

  engine_type        = "RabbitMQ"
  engine_version     = var.mq_engine_version
  host_instance_type = var.mq_instance_type

  # 배포 모드
  deployment_mode    = var.mq_deployment_mode

  # CLUSTER_MULTI_AZ는 노드 3개를 서로 다른 AZ에 두므로 Subnet 3개가 필요하고,
  # SINGLE_INSTANCE는 노드가 하나라 Subnet도 하나만 쓴다.
  subnet_ids = var.mq_deployment_mode == "CLUSTER_MULTI_AZ" ? var.private_data_subnet_ids : [var.private_data_subnet_ids[0]]
  security_groups     = [var.data_sg_id]
  publicly_accessible = false

  # 인증 방식
  # simple = 브로커 내부 사용자. LDAP 필요 시 ldap_server_metadata + "ldap"
  authentication_strategy = "simple"

  user {
    username = var.mq_username
    password = random_password.mq.result
    console_access = true # 관리자 콘솔 접속 허용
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

  depends_on = [
    aws_cloudwatch_log_group.mq_general,
  ]

  lifecycle {
    prevent_destroy = true
  }
}
