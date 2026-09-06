data "aws_caller_identity" "current" {}
data "aws_region" "current" {}
data "aws_partition" "current" {}

# 인터넷이 있는 빌드 환경에서 업로드한다. Bastion은 VPC의 S3 Gateway Endpoint로 읽는다.
resource "aws_s3_bucket" "tools" {
  bucket        = "${var.name_prefix}-tools-${data.aws_caller_identity.current.account_id}"
  force_destroy = false
  tags          = merge(var.common_tags, { Name = "${var.name_prefix}-tools" })
}

resource "aws_s3_bucket_public_access_block" "tools" {
  bucket                  = aws_s3_bucket.tools.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "tools" {
  bucket = aws_s3_bucket.tools.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "tools" {
  bucket = aws_s3_bucket.tools.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}

# 설치할 객체 하나만 읽는다. 쓰기 및 ListBucket 권한은 부여하지 않는다.
resource "aws_iam_role_policy" "bastion_tools" {
  count = var.bastion_tools_bundle == null ? 0 : 1
  name  = "${var.name_prefix}-bastion-tools"
  role  = element(reverse(split("/", var.bastion_role_arn)), 0)
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["s3:GetObject"]
      Resource = "${aws_s3_bucket.tools.arn}/${var.bastion_tools_bundle.key}"
    }]
  })
}

# downloadContent는 SSM Agent의 자격증명을 쓴다. AWS CLI 설치 전에도 다운로드할 수 있다.
resource "aws_ssm_document" "bastion_tools" {
  name            = "${var.name_prefix}-install-tools"
  document_type   = "Command"
  document_format = "JSON"
  tags            = var.common_tags
  content = jsonencode({
    schemaVersion = "2.2"
    description   = "Install a SHA-256 pinned Linux x86_64 tool bundle using private S3 access"
    parameters = {
      BundleKey = {
        type           = "String"
        allowedPattern = "^bastion/[a-zA-Z0-9._/-]+\\.tar\\.gz$"
      }
      BundleSha256 = {
        type           = "String"
        allowedPattern = "^[a-f0-9]{64}$"
      }
    }
    mainSteps = [
      {
        action = "aws:downloadContent"
        name   = "DownloadTools"
        inputs = {
          sourceType = "S3"
          sourceInfo = jsonencode({ path = "https://${aws_s3_bucket.tools.bucket}.s3.${data.aws_region.current.region}.${data.aws_partition.current.dns_suffix}/{{ BundleKey }}" })
          # 새 인스턴스에서도 디렉터리로 해석되도록 끝의 /를 유지한다.
          destinationPath = "/var/lib/emr-tools/"
        }
      },
      {
        action = "aws:runShellScript"
        name   = "VerifyAndInstall"
        inputs = {
          timeoutSeconds = "300"
          runCommand = [
            "set -eu",
            "test \"$(uname -m)\" = x86_64",
            "bundle='/var/lib/emr-tools/'$(basename '{{ BundleKey }}')",
            "printf '%s  %s\\n' '{{ BundleSha256 }}' \"$bundle\" | sha256sum -c -",
            "install_dir='/opt/emr-tools/{{ BundleSha256 }}'",
            "mkdir -p \"$install_dir\"",
            "tar -xzf \"$bundle\" -C \"$install_dir\"",
            "for tool in kubectl helm eksctl; do test -f \"$install_dir/$tool\"; install -m 0755 \"$install_dir/$tool\" \"/usr/local/bin/$tool\"; done",
            "test -f \"$install_dir/aws/install\"",
            "sh \"$install_dir/aws/install\" --install-dir /usr/local/aws-cli --bin-dir /usr/local/bin --update",
            "/usr/local/bin/aws --version",
            "/usr/local/bin/kubectl version --client=true",
            "/usr/local/bin/helm version --short",
            "/usr/local/bin/eksctl version"
          ]
        }
      }
    ]
  })
}

# null이면 버킷/문서만 만든다. 업로드 후 key와 sha256을 넣은 다음 apply한다.
resource "aws_ssm_association" "bastion_tools" {
  count            = var.bastion_tools_bundle == null ? 0 : 1
  name             = aws_ssm_document.bastion_tools.name
  document_version = aws_ssm_document.bastion_tools.latest_version
  association_name = "${var.name_prefix}-bastion-tools"
  parameters = {
    BundleKey    = var.bastion_tools_bundle.key
    BundleSha256 = var.bastion_tools_bundle.sha256
  }
  targets {
    key    = "InstanceIds"
    values = [aws_instance.bastion.id]
  }
  wait_for_success_timeout_seconds = 600
  depends_on                       = [aws_iam_role_policy.bastion_tools]
}
