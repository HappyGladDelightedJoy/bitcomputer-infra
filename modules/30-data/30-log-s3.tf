# 컨테이너 로그 · CloudFront · WAF · ALB 액세스 로그를 담는 버킷
#
# X-ray 산출물 버킷(35-xray-s3.tf)과 분리한다 — 담는 것의 성격과 보존 정책이
# 다르다. 로그는 버전 관리가 필요 없고(덮어쓸 일이 없다) 오래된 것은 그냥 만료.
resource "aws_s3_bucket" "logs" {
  bucket = "${var.name_prefix}-logs-${data.aws_caller_identity.current.account_id}"

  force_destroy = false

  lifecycle {
    prevent_destroy = true
  }

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-logs"
  })
}

resource "aws_s3_bucket_versioning" "logs" {
  bucket = aws_s3_bucket.logs.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "logs" {
  bucket = aws_s3_bucket.logs.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "logs" {
  bucket = aws_s3_bucket.logs.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}


resource "aws_s3_bucket_lifecycle_configuration" "logs" {
  bucket = aws_s3_bucket.logs.id
  rule {
    id     = "logs-retention"
    status = "Enabled"
    filter {}

    dynamic "transition" {
      for_each = var.logs_ia_transition_days == null ? [] : [var.logs_ia_transition_days]
      content {
        days          = transition.value
        storage_class = "STANDARD_IA"
      }
    }
    dynamic "transition" {
      for_each = var.logs_glacier_transition_days == null ? [] : [var.logs_glacier_transition_days]
      content {
        days          = transition.value
        storage_class = "GLACIER_IR"
      }
    }
    expiration { days = var.logs_expiration_days }
    noncurrent_version_expiration { noncurrent_days = var.logs_noncurrent_expiration_days }

    abort_incomplete_multipart_upload { days_after_initiation = 7 }
  }
  depends_on = [aws_s3_bucket_versioning.logs]
}
