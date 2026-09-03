# xray 버킷
# 용도: CheXpert 사례 산출물 · 질의 히트맵 · SQUID 가중치 저장
# versioning >
# 버전 관리를 켜고, 비현재 버전을 30일 후 만료시켜 버전 관리 비용이 무한정 누적되지 않게 한다.
resource "aws_s3_bucket" "xray" {
  bucket        = "${var.name_prefix}-xray-${data.aws_caller_identity.current.account_id}"
  force_destroy = false

  tags = merge(var.common_tags, {
    Name    = "${var.name_prefix}-xray"
    Purpose = "xray-artifacts"
  })

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_public_access_block" "xray" {
  bucket                  = aws_s3_bucket.xray.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}


resource "aws_s3_bucket_versioning" "xray" {
  bucket = aws_s3_bucket.xray.id
  versioning_configuration {
    status = "Enabled"
  }
}


resource "aws_s3_bucket_server_side_encryption_configuration" "xray" {
  bucket = aws_s3_bucket.xray.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# 이유: 산출물(가중치·히트맵)은 재생성 비용이 커서 만료는 걸지 않는다.
#       접근 빈도 저하만 대응해 IA 로 내려 저장 비용 절감.
#       필요 시 Glacier / Deep Archive 로 더 내리는 규칙 추가.
resource "aws_s3_bucket_lifecycle_configuration" "xray" {
  bucket = aws_s3_bucket.xray.id

  rule {
    id     = "xray-cold-transition"
    status = "Enabled"
    filter {}

    transition {
      days          = var.xray_ia_transition_days
      storage_class = "STANDARD_IA"
    }

    noncurrent_version_expiration {
      noncurrent_days = 90
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }

  # prod쪽에서 제안한 기존 규칙:
  /*
  rule {
    id     = "expire-noncurrent-after-30-days"
    status = "Enabled"

    filter {}

    noncurrent_version_expiration {
      noncurrent_days = 30
    }
  }
  */
}