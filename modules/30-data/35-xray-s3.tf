# CheXpert 사례 산출물 · 질의 히트맵 · SQUID 가중치를 담는 버킷
#
# 질의 히트맵은 추론 한 번마다 파일 하나씩 무한히 쌓인다. 버전 관리를 켜 두는
# 이유는 실수로 덮어쓰거나 지운 산출물을 복구하기 위해서고, 비현재 버전을
# 30일 후 만료시켜 버전 관리 비용이 무한정 누적되지 않게 한다.
resource "aws_s3_bucket" "xray" {
  bucket = "${var.name_prefix}-xray-${data.aws_caller_identity.current.account_id}"

  force_destroy = false

  lifecycle {
    prevent_destroy = true
  }

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-xray"
  })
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

resource "aws_s3_bucket_public_access_block" "xray" {
  bucket = aws_s3_bucket.xray.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}


resource "aws_s3_bucket_lifecycle_configuration" "xray" {
  bucket = aws_s3_bucket.xray.id
  rule {
    id     = "xray-retention"
    status = "Enabled"
    filter {}

    transition {
      days          = var.xray_ia_transition_days
      storage_class = "STANDARD_IA"
    }
    noncurrent_version_expiration { noncurrent_days = var.xray_noncurrent_expiration_days }

    abort_incomplete_multipart_upload { days_after_initiation = 7 }
  }
  depends_on = [aws_s3_bucket_versioning.xray]
}
