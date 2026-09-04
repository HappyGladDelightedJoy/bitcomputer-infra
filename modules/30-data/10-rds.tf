# ═══════════════════════════════════════════════════════════════════
# KMS
# ═══════════════════════════════════════════════════════════════════

# 이유: 저장 데이터와 마스터 비밀번호 시크릿을 같은 CMK 로 암호화한다.
#       enable_key_rotation = true 로 매년 자동 회전 (AWS 관리, 기존
#       데이터는 구 버전 키로 복호화되므로 재암호화 불필요).
#       deletion_window_in_days = 30 은 실수 삭제 방지 완충 기간.
resource "aws_kms_key" "rds" {
  description             = "${var.name_prefix}-rds encryption"
  enable_key_rotation     = true
  deletion_window_in_days = 30

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-rds-kms"
  })
}

resource "aws_kms_alias" "rds" {
  name          = "alias/${var.name_prefix}-rds"
  target_key_id = aws_kms_key.rds.key_id
}


# ═══════════════════════════════════════════════════════════════════
# CloudWatch Log Groups
# ═══════════════════════════════════════════════════════════════════

# 이유: RDS 가 자동으로 log group 을 만들 때는 retention 이 무제한(Never
#       expire) 으로 설정된다. 사전 생성으로 retention 을 강제한다.
#       이름은 RDS 가 기대하는 형식과 반드시 일치해야 한다:
#         /aws/rds/instance/<identifier>/<log-type>
#       한 글자라도 다르면 RDS 는 자기가 새로 만들면서 무제한 retention 을
#       재현한다.
resource "aws_cloudwatch_log_group" "rds_error" {
  name              = "/aws/rds/instance/${var.name_prefix}-rds/error"
  retention_in_days = var.rds_log_retention_days

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-rds-log-error"
  })
}

resource "aws_cloudwatch_log_group" "rds_slowquery" {
  name              = "/aws/rds/instance/${var.name_prefix}-rds/slowquery"
  retention_in_days = var.rds_log_retention_days

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-rds-log-slowquery"
  })
}


# ═══════════════════════════════════════════════════════════════════
# DB Subnet Group
# ═══════════════════════════════════════════════════════════════════

# 이유: Multi-AZ 는 최소 2 개 AZ 의 서브넷이 필요하다. 3 개 넣어도 무방
#       (RDS 가 그중 2 개를 골라 primary/standby 배치).
resource "aws_db_subnet_group" "main" {
  name       = "${var.name_prefix}-rds-subnet-group"
  subnet_ids = var.private_data_subnet_ids

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-rds-subnet-group"
  })
}


# ═══════════════════════════════════════════════════════════════════
# DB Parameter Group
# ═══════════════════════════════════════════════════════════════════

# 이유: enabled_cloudwatch_logs_exports 로 slowquery 를 지정해도 MySQL 의
#       slow_query_log 파라미터가 꺼져 있으면 실제 슬로우 쿼리 자체가
#       기록되지 않는다. log group 은 생성되고 CloudWatch export 도 활성
#       상태지만 로그는 항상 비어 있는 사고가 발생한다.
#       log_output = FILE 이 아니면 (예: TABLE) CloudWatch 로도 안 나간다.
resource "aws_db_parameter_group" "main" {
  name   = "${var.name_prefix}-rds-pg"
  family = var.rds_parameter_group_family

  parameter {
    name  = "slow_query_log"
    value = "1"
  }

  parameter {
    name  = "long_query_time"
    value = var.rds_slow_query_threshold_seconds
  }

  parameter {
    name  = "log_output"
    value = "FILE"
  }

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-rds-pg"
  })
}


# ═══════════════════════════════════════════════════════════════════
# RDS Instance
# ═══════════════════════════════════════════════════════════════════

resource "aws_db_instance" "main" {
  identifier = "${var.name_prefix}-rds"

  # 엔진
  # 이유: engine_version 은 로컬 compose 와 반드시 일치. 로컬에서 안 잡히던
  #       버그가 프로덕션에서만 재현되는 최악의 상황을 막는 최소 조건.
  engine         = "mysql"
  engine_version = var.rds_engine_version
  instance_class = var.rds_instance_class

  # 스토리지
  # gp3 는 baseline IOPS/throughput 이 크기와 무관하게 고정이라 작은
  # 볼륨에서도 gp2 보다 성능이 안정적. max_allocated_storage 는 오토스케일
  # 상한이며, allocated_storage 에 도달하면 RDS 가 자동 확장하되 이 값을
  # 넘지 않는다.
  storage_type          = "gp3"
  allocated_storage     = var.rds_allocated_storage
  max_allocated_storage = var.rds_max_allocated_storage
  storage_encrypted     = true
  kms_key_id            = aws_kms_key.rds.arn

  # 네트워크
  db_subnet_group_name   = aws_db_subnet_group.main.name
  vpc_security_group_ids = [var.data_sg_id]
  publicly_accessible    = false
  multi_az               = true

  # DB
  # 이유: 적재 스크립트가 이 이름을 하드코딩으로 본다. 변경 시 스크립트도
  #       함께 수정 필요.
  db_name              = var.rds_db_name
  parameter_group_name = aws_db_parameter_group.main.name

  # 인증
  # 이유: manage_master_user_password = true 이면 AWS 가 시크릿을 생성·
  #       저장·회전까지 대신 관리. 코드/tfvars 에 평문 비밀번호가 존재
  #       하지 않고, Terraform state 에도 password 값이 남지 않는다
  #       (시크릿 ARN 만 저장).
  #       MQ 스택에서 이 옵션이 없어 Secrets Manager 를 수동으로 얽어야
  #       했던 것과 대비되는 부분.
  #       애플리케이션은 External Secrets Operator 가 이 시크릿 ARN 을
  #       참조해 K8s Secret 으로 동기화하여 수신.
  username                      = var.rds_master_username
  manage_master_user_password   = true
  master_user_secret_kms_key_id = aws_kms_key.rds.arn

  # 백업
  # 이유: backup_window 는 UTC. KST 로 환산 필요. maintenance_window 와
  #       겹치지 않게 배치.
  backup_retention_period = var.rds_backup_retention_days
  backup_window           = var.rds_backup_window
  maintenance_window      = var.rds_maintenance_window
  copy_tags_to_snapshot   = true

  # 로그
  # 이유: 사전 생성한 log group 이름과 정확히 일치할 때만 그것을 재사용.
  #       depends_on 은 apply 순서 보장용.
  enabled_cloudwatch_logs_exports = ["error", "slowquery"]

  # 삭제 보호 및 최종 스냅샷
  # 이유: deletion_protection 은 콘솔/CLI 삭제를 막고, skip_final_snapshot
  #       = false 는 삭제 시 스냅샷을 강제. 둘 다 실수 삭제로 인한 데이터
  #       손실을 이중으로 방어.
  deletion_protection       = true
  skip_final_snapshot       = false
  final_snapshot_identifier = "${var.name_prefix}-rds-final"

  auto_minor_version_upgrade = true

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-rds"
  })

  depends_on = [
    aws_cloudwatch_log_group.rds_error,
    aws_cloudwatch_log_group.rds_slowquery,
  ]

  lifecycle {
    prevent_destroy = true
  }
}