resource "aws_db_subnet_group" "main" {
  name       = "${var.name_prefix}-rds"
  subnet_ids = var.private_data_subnet_ids

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-rds"
  })
}

# slow_query_log를 켜 두면 애플리케이션이 어떤 쿼리에서 느려지는지 CloudWatch
# Logs로 바로 볼 수 있다. long_query_time=2초는 API 응답 시간 예산과 맞춘 값이다.
resource "aws_db_parameter_group" "main" {
  name   = "${var.name_prefix}-rds-mysql84"
  family = var.rds_parameter_group_family

  dynamic "parameter" {
    for_each = var.enable_external_replication ? [1] : []
    content {
      name         = "binlog_format"
      value        = "ROW"
      apply_method = "immediate"
    }
  }

  dynamic "parameter" {
    for_each = var.enable_failback_target ? [1] : []
    content {
      name         = "local_infile"
      value        = "1"
      apply_method = "immediate"
    }
  }

  parameter {
    name  = "log_output"
    value = "FILE"
  }

  parameter {
    name  = "slow_query_log"
    value = "1"
  }

  parameter {
    name  = "long_query_time"
    value = tostring(var.rds_slow_query_threshold_seconds)
  }

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-rds-mysql84"
  })
}

resource "aws_db_instance" "main" {
  identifier = "${var.name_prefix}-rds"

  engine         = "mysql"
  engine_version = var.rds_engine_version
  instance_class = var.rds_instance_class

  # 20GiB로 시작해 100GiB까지 자동 확장. gp3는 io1/io2 없이도 기본 IOPS/처리량이
  # 넉넉해 이 규모에서는 별도 프로비저닝이 필요 없다.
  allocated_storage     = var.rds_allocated_storage
  max_allocated_storage = var.rds_max_allocated_storage
  storage_type          = "gp3"
  storage_encrypted     = true
  kms_key_id            = var.rds_kms_key_arn

  db_subnet_group_name   = aws_db_subnet_group.main.name
  parameter_group_name   = aws_db_parameter_group.main.name
  vpc_security_group_ids = [var.rds_security_group_id]
  publicly_accessible    = false

  multi_az = var.rds_multi_az

  # 적재 스크립트와 애플리케이션 설정이 이 DB 이름을 그대로 참조한다.
  db_name  = var.rds_db_name
  username = var.rds_master_username

  # 비밀번호를 여기서 만들지 않는다. AWS가 Secrets Manager에 직접 만들고
  # 회전까지 관리한다 — tfvars나 state에 평문 비밀번호가 남지 않는다.
  manage_master_user_password = true
  # null keeps the existing AWS-managed secret key; a CMK is an explicit opt-in.
  master_user_secret_kms_key_id = var.rds_master_user_secret_kms_key_id

  backup_retention_period = var.rds_backup_retention_days
  backup_window           = var.rds_backup_window
  maintenance_window      = var.rds_maintenance_window
  copy_tags_to_snapshot   = true
  deletion_protection     = var.rds_deletion_protection

  # 삭제 보호와 별개로, 실수로 destroy가 실행돼도 마지막 데이터는 남긴다.
  skip_final_snapshot       = false
  final_snapshot_identifier = "${var.name_prefix}-rds-final-${formatdate("YYYYMMDD-hhmmss", timestamp())}"

  enabled_cloudwatch_logs_exports = ["error", "slowquery"]

  auto_minor_version_upgrade = true
  apply_immediately          = false

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-rds"
  })

  depends_on = [aws_cloudwatch_log_group.rds]

  lifecycle {
    prevent_destroy = true
    ignore_changes = [
      # timestamp()는 매 plan마다 값이 바뀐다. final_snapshot_identifier는
      # 실제 삭제 시점에만 의미가 있으므로 이후 diff에서 제외한다.
      final_snapshot_identifier,
    ]
  }
}
