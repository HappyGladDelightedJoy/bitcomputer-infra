resource "aws_elasticache_subnet_group" "main" {
  name       = "${var.name_prefix}-redis"
  subnet_ids = var.private_data_subnet_ids

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-redis"
  })
}

# 엔진 기본값 default.redis7 의 maxmemory-policy 는 volatile-lru 다. 이 Redis 에 들어가는 키는
# 전부 TTL 을 갖지만 성격이 둘로 갈린다.
#   - blacklist:<sha256> — 로그아웃한 access token. TTL 이 토큰 잔여 수명(최대 28800초)이고,
#     축출되면 로그아웃된 토큰이 되살아난다. 보안 결함이다.
#   - emr:v2:*           — 읽기 캐시. TTL 120초(환자·진료) 또는 600초(기준 데이터)이고,
#     사라져도 DB 에서 다시 읽으면 그만이다.
# volatile-lru 는 둘을 같은 축출 풀에 놓고 최근 사용 순서로만 고르므로, 조회가 뜸한 블랙리스트
# 키가 캐시보다 먼저 밀려날 수 있다. volatile-ttl 은 남은 TTL 이 짧은 것부터 버리므로
# 120~600초짜리 캐시가 28800초짜리 블랙리스트보다 항상 먼저 나간다 — 원하는 순서다.
#
# noeviction 도 후보였지만 쓰지 않는다. 메모리가 차면 쓰기가 OOM 으로 실패하는데, 캐시 쓰기는
# CacheErrorHandler 가 삼켜 DB 폴백으로 끝나는 반면 TokenBlacklistService 는 RedisTemplate 을
# 직접 써서 그 경로를 타지 않는다. 즉 메모리가 차는 순간 새 로그아웃 자체가 실패한다.
# 옛 블랙리스트 키를 지키려고 새 블랙리스트 키를 못 쓰게 되는 맞바꿈이라 거꾸로다.
#
# reserved-memory-percent 는 기본값 25 를 그대로 둔다. 바꾸면 사용 가능 메모리가 달라진다.
# 나머지를 family 기본값으로 두는 것은 "조건부 수정 파라미터는 현재 그룹과 값이 같아야 한다"는
# ElastiCache 의 파라미터 그룹 교체 제약도 함께 만족시킨다.
resource "aws_elasticache_parameter_group" "main" {
  name   = "${var.name_prefix}-${var.redis_parameter_group_family}"
  family = var.redis_parameter_group_family

  # maxmemory-policy 는 redis7 family 에서 ChangeType=immediate 인 동적 파라미터라
  # 재부팅이 필요 없다. 재부팅은 노드의 캐시 내용을 통째로 날리므로 — 즉 블랙리스트 키까지
  # 지우므로 — 이 구분이 중요하다.
  parameter {
    name  = "maxmemory-policy"
    value = var.redis_maxmemory_policy
  }

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-${var.redis_parameter_group_family}"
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

  # provider 스키마의 parameter_group_name 에는 ForceNew 가 없다. 변경은
  # ModifyReplicationGroup 의 CacheParameterGroupName 으로 나가는 제자리 수정이라
  # replication group 이 교체되지 않는다 — 노드가 유지되니 블랙리스트 키도 남는다.
  parameter_group_name = aws_elasticache_parameter_group.main.name

  at_rest_encryption_enabled = true

  # 평문 6379를 그대로 쓴다. 켜려면 애플리케이션 커넥션 문자열과 클라이언트
  # 라이브러리 설정을 함께 바꿔야 해서 이번 범위에 넣지 않았다 (design doc 4절).
  transit_encryption_enabled = false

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
