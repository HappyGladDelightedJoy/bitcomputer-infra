# S3 객체 소유권을 버킷 소유 계정으로 강제
# ACL을 사용하지 않고 IAM 및 Bucket Policy로만 접근 권한을 관리
resource "aws_s3_bucket_ownership_controls" "terraform_state" {
  bucket = aws_s3_bucket.terraform_state.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

# State 파일의 이전 버전을 보존
resource "aws_s3_bucket_versioning" "terraform_state" {
  bucket = aws_s3_bucket.terraform_state.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "terraform_state" {
  bucket = aws_s3_bucket.terraform_state.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# 버킷과 객체가 실수로 인터넷에 공개되는 것을 차단
# 네 가지 설정을 모두 호라성화하여 Public ACL과 Public Bucket Policy를 막는다.
resource "aws_s3_bucket_public_access_block" "terraform_state" {
  bucket = aws_s3_bucket.terraform_state.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# State 버킷에 적용할 bucket Policy JSON을 생성
# 암호화되지 않은 HTTP 요청을 거부하고 HTTPS 요청만 허용
data "aws_iam_policy_document" "terraform_state" {
  statement {
    sid    = "DenyInsecureTransport"
    effect = "Deny"

    # HTTP 요청일 경우 S3의 모든 작업을 거부
    actions = ["s3:*"]

    # 버킷 자체와 버킷 안의 모든 객체에 정책을 적용
    resources = [
      aws_s3_bucket.terraform_state.arn,
      "${aws_s3_bucket.terraform_state.arn}/*"
    ]

    # 모든 요청 주체를 대상으로 검사
    # 모든 사용자를 허용하는 것이 아니라 아래 조건에 해당하면 거부한다는 의미
    principals {
      type        = "*"
      identifiers = ["*"]
    }

    # aws:SecureTransport가 false인 HTTP 요청만 거부
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

# 위에서 생성한 HTTPS 강제 정책을 State 버킷에 연결
resource "aws_s3_bucket_policy" "terraform_state" {
  bucket = aws_s3_bucket.terraform_state.id
  policy = data.aws_iam_policy_document.terraform_state.json

  # Public Access Block 설정이 먼저 적용된 후 Bucket Policy를 연결하도록 순서를 명시
  depends_on = [
    aws_s3_bucket_public_access_block.terraform_state
  ]
}
