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

  # 평문 6379를 그대로 쓴다. 켜려면 애플리케이션 커넥션 문자열과 클라이언트
  # 라이브러리 설정을 함께 바꿔야 해서 이번 범위에 넣지 않았다 (design doc 4절).
  transit_encryption_enabled = false

  snapshot_retention_limit   = var.redis_snapshot_retention_days
  snapshot_window            = var.redis_snapshot_window
  maintenance_window         = var.redis_maintenance_window
  auto_minor_version_upgrade = true
  apply_immediately          = false

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-redis"
  })
}
