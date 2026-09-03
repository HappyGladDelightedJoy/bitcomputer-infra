# 이 파일은 애플리케이션 계층이 쓰는 두 버킷을 만든다:
#   - logs : 컨테이너 로그 · CloudFront · WAF · ALB 액세스 로그
#   - xray : CheXpert 사례 산출물 · 질의 히트맵 · SQUID 가중치
# 여기서는 버킷 자체와 공통 보안·수명주기 설정만 담당한다.
#
# logs 버킷
# 용도: 컨테이너 로그 · CloudFront · WAF · ALB 액세스 로그 통합 저장

resource "aws_s3_bucket" "logs" {
  bucket        = "${var.name_prefix}-logs-${data.aws_caller_identity.current.account_id}"
  force_destroy = false

  tags = merge(var.common_tags, {
    Name    = "${var.name_prefix}-logs"
    Purpose = "access-logs"
  })

  lifecycle {
    prevent_destroy = true # 실수 삭제 방지. tfstate 버킷과 동일 정책
  }
}

# 이유: 퍼블릭 접근 전면 차단. S3 보안 기본값
resource "aws_s3_bucket_public_access_block" "logs" {
  bucket                  = aws_s3_bucket.logs.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}


# 이유: 실수 삭제 · 덮어쓰기 대비. 버전 유지 안할경우 "Disabled" 로 설정
resource "aws_s3_bucket_versioning" "logs" {
  bucket = aws_s3_bucket.logs.id

  versioning_configuration {
    status = "Enabled"
  }
}

# 주의: ALB 액세스 로그는 SSE-KMS 미지원 (SSE-S3 만 가능).
#      ALB 로그를 이 버킷에 쓸 계획이면 sse_algorithm 을 "AES256" 으로 바꿔야 한다.
resource "aws_s3_bucket_server_side_encryption_configuration" "logs" {
  bucket = aws_s3_bucket.logs.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# 이유: 로그는 시간이 지나면 접근 빈도가 급감하므로 IA -> Glacier IR -> 만료
#       규제/감사 요건이 있으면 expiration_days 를 크게 조정
resource "aws_s3_bucket_lifecycle_configuration" "logs" {
  bucket = aws_s3_bucket.logs.id

  rule {
    id     = "logs-tiering-and-expire"
    status = "Enabled"
    filter {}

    transition {
      days          = var.logs_ia_transition_days
      storage_class = "STANDARD_IA"
    }
    transition {
      days          = var.logs_glacier_transition_days
      storage_class = "GLACIER_IR"
    }
    expiration {
      days = var.logs_expiration_days
    }

    # 이유: 이전 버전은 짧게 유지. 감사용 최신본만 살아있으면 충분
    noncurrent_version_expiration {
      noncurrent_days = 30
    }

    # 이유: 실패한 멀티파트 업로드가 스토리지 요금으로 남지 않게 정리
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }

  # prod 환경에서 설정했던 정책: 90일 이후 파기.
  /*
  rule {
    id     = "expire-after-90-days"
    status = "Enabled"

    filter {}

    expiration {
      days = 90
    }
  }
  */
}