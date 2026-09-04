# 30-data / elasticache (Redis)
# Cluster Mode Disabled 복제 그룹. primary 1 + replica 2, 3 AZ 자동 배치
# 인증: IAM Auth (Redis 7.0+ 지원). auth_token 방식은 아래 주석 참조
# SG: 20-security 공유 data SG (RDS/MQ/EFS 와 공용)
# 서브넷 그룹: private data 3 AZ

resource "aws_elasticache_subnet_group" "main" {
  name        = "${var.name_prefix}-redis-subnet-group"
  description = "Private data subnets for Redis"
  subnet_ids  = var.private_data_subnet_ids

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-redis-subnet-group"
  })
  # 아래 노드와 구별하기 위해 위처럼 이름을 지었으나 다른 리소스와 통일하려면
  # name_prefix-redis로 변경
}

# 파라미터 그룹 (커스텀)
# 이유: 기본 파라미터 그룹은 수정 불가. 운영 중 파라미터 튜닝 (maxmemory-policy 등)
#       을 하려면 커스텀 그룹 필수.
# 예비용으로 넣어둠
/*
resource "aws_elasticache_parameter_group" "redis" {
  name        = "${var.name_prefix}-redis-pg"
  family      = var.redis_parameter_group_family
  description = "Redis parameter group for ${var.name_prefix}"

  # 캐시 용도 기본 정책. 세션·데이터 저장 용도라면 noeviction 등으로 변경
  parameter {
    name  = "maxmemory-policy"
    value = "allkeys-lru"
  }

  tags = var.common_tags

  lifecycle {
    create_before_destroy = true
  }
}
*/


# 복제 그룹
resource "aws_elasticache_replication_group" "main" {
  replication_group_id = "${var.name_prefix}-redis"
  description          = "Session/cache store"

  engine         = "redis"
  engine_version = var.redis_engine_version
  node_type      = var.redis_node_type
  port           = 6379

  # 노드 구성
  # Primary 1개 + Replica(redis_replicas)개.
  num_cache_clusters = 1 + var.redis_replicas

  # 네트워크
  subnet_group_name  = aws_elasticache_subnet_group.main.name
  security_group_ids = [var.data_sg.id]

  # Replica가 없으면(0) 장애 조치할 대상 자체가 없어 두 옵션 모두 끈다.
  multi_az_enabled           = var.redis_replicas > 0
  automatic_failover_enabled = var.redis_replicas > 0

  # 암호화
  at_rest_encryption_enabled = true
   #켜려면 애플리케이션 커넥션 문자열과 클라이언트
   # 라이브러리 설정을 함께 바꿔야 해서 이번 범위에 넣지 않았다 (design doc 4절).
  transit_encryption_enabled = false
  # transit_encryption_mode    = "required" # TLS 강제

  # 인증
  # 방식 A) IAM Auth (현재 코드) - state 노출 없음. aws_elasticache_user 를 20-security 에서 관리
  # 방식 B) auth_token - state 에 평문 노출. 필요 시 아래 주석 해제하고 위 방식 A 관련 부분 제거
  # auth_token                 = data.aws_secretsmanager_secret_version.redis_auth.secret_string
  # auth_token_update_strategy = "ROTATE"

  # 백업
  snapshot_retention_limit = var.redis_snapshot_retention_days
  snapshot_window          = var.redis_snapshot_window

  # 유지보수
  maintenance_window         = var.redis_maintenance_window
  auto_minor_version_upgrade = true
  apply_immediately          = false

  
  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-redis"
  })


# 필요없을 경우 하단은 삭제 가능. 
# 파라미터 (커스텀 그룹을 생성했을 경우)
# parameter_group_name = aws_elasticache_parameter_group.redis.name
/*
# CloudWatch 로그 그룹 사전 생성 (RDS 와 동일 이유 - retention 강제)
resource "aws_cloudwatch_log_group" "redis_slow" {
  name              = "/aws/elasticache/${var.name_prefix}-redis/slow-log"
  retention_in_days = var.redis_log_retention_days
  kms_key_id        = var.redis_kms_key_arn

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-redis-log-slow"
  })
}

resource "aws_cloudwatch_log_group" "redis_engine" {
  name              = "/aws/elasticache/${var.name_prefix}-redis/engine-log"
  retention_in_days = var.redis_log_retention_days
  kms_key_id        = var.redis_kms_key_arn

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-redis-log-engine"
  })
}

  depends_on = [
    aws_cloudwatch_log_group.redis_slow,
    aws_cloudwatch_log_group.redis_engine,
  ]

  lifecycle {
    prevent_destroy = true
  }
*/

}
