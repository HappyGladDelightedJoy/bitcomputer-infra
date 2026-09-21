resource "aws_elasticache_subnet_group" "main" {
  name       = "${var.name_prefix}-redis"
  subnet_ids = var.private_data_subnet_ids

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-redis"
  })
}

resource "aws_elasticache_replication_group" "main" {
  replication_group_id = "${var.name_prefix}-redis"
  description          = "Session/cache store for bitcomputer"

  engine         = "redis"
  engine_version = var.redis_engine_version
  node_type      = var.redis_node_type
  port           = 6379

  # Primary 1개 + Replica(redis_replicas)개.
  num_cache_clusters = 1 + var.redis_replicas

  # Replica가 없으면(0) 장애 조치할 대상 자체가 없어 두 옵션 모두 끈다.
  multi_az_enabled           = var.redis_replicas > 0
  automatic_failover_enabled = var.redis_replicas > 0

  subnet_group_name  = aws_elasticache_subnet_group.main.name
  security_group_ids = [var.elasticache_security_group_id]

  at_rest_encryption_enabled = true

  # 기본 false라 평문 6379를 그대로 쓴다 - 켜려면 애플리케이션 커넥션 문자열과 클라이언트
  # 라이브러리 설정을 함께 바꿔야 한다(design doc 4절). 단계 전환은 redis_transit_encryption_mode 설명 참고.
  transit_encryption_enabled = var.redis_transit_encryption_enabled
  transit_encryption_mode    = var.redis_transit_encryption_mode

  # AUTH 배선(auth_token_wo 등)은 이 PR에 없다 - ephemeral 자원이 이 저장소의
  # mock_provider 기반 unit test 를 깨뜨려 다음 PR로 미뤘다. PR 설명·notes 참고.

  snapshot_retention_limit   = var.redis_snapshot_retention_days
  snapshot_window            = var.redis_snapshot_window
  maintenance_window         = var.redis_maintenance_window
  auto_minor_version_upgrade = true

  # 로그 전달 변경은 AWS가 apply-immediately를 요구한다. 로그 전달을 켜는 apply에서만
  # true로 두고 다음 PR에서 되돌린다. 계속 true면 노드 타입·엔진 변경도 정비 창을 기다리지 않는다.
  apply_immediately = var.redis_apply_immediately

  # slow-log 전달은 ForceNew가 아닌 제자리 수정이고 엔진 7.1에서 지원한다.
  # 꺼져 있으면 블록이 없어 운영 중인 replication group plan이 그대로다.
  dynamic "log_delivery_configuration" {
    for_each = var.enable_redis_slow_log ? [aws_cloudwatch_log_group.redis_slow[0].name] : []
    content {
      destination      = log_delivery_configuration.value
      destination_type = "cloudwatch-logs"
      log_format       = "json"
      log_type         = "slow-log"
    }
  }

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-redis"
  })
}
