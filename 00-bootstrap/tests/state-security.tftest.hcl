# Inspect the real policy-document inputs during plan. JSON rendering waits for
# bucket creation, so account lookup and the future bucket ARN are replaced below.
# Credentials, metadata and account discovery are disabled; no AWS calls are needed.
provider "aws" {
  region                      = "ap-northeast-2"
  access_key                  = "testing"
  secret_key                  = "testing"
  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_requesting_account_id  = true
}

override_data {
  target = data.aws_caller_identity.current
  values = {
    account_id = "123456789012"
    arn        = "arn:aws:iam::123456789012:user/terraform-test"
    user_id    = "terraform-test"
  }
}

override_resource {
  target          = aws_s3_bucket.terraform_state
  override_during = plan
  values = {
    arn = "arn:aws:s3:::emr-platform-tfstate-123456789012"
    id  = "emr-platform-tfstate-123456789012"
  }
}

run "insecure_transport_is_denied_for_bucket_and_state_objects" {
  command = plan

  assert {
    condition = (
      toset(one(data.aws_iam_policy_document.terraform_state.statement).resources) == toset([
        "arn:aws:s3:::emr-platform-tfstate-123456789012",
        "arn:aws:s3:::emr-platform-tfstate-123456789012/*",
      ])
    )
    error_message = "The HTTPS-only policy must cover the bucket and all state/lock objects, without covering other buckets."
  }

  assert {
    condition = (
      one(data.aws_iam_policy_document.terraform_state.statement).effect == "Deny" &&
      toset(one(data.aws_iam_policy_document.terraform_state.statement).actions) == toset(["s3:*"]) &&
      one(one(data.aws_iam_policy_document.terraform_state.statement).principals).type == "*" &&
      toset(one(one(data.aws_iam_policy_document.terraform_state.statement).principals).identifiers) == toset(["*"]) &&
      one(one(data.aws_iam_policy_document.terraform_state.statement).condition).test == "Bool" &&
      one(one(data.aws_iam_policy_document.terraform_state.statement).condition).variable == "aws:SecureTransport" &&
      toset(one(one(data.aws_iam_policy_document.terraform_state.statement).condition).values) == toset(["false"])
    )
    error_message = "All principals must be denied insecure S3 requests; HTTPS requests must not match this deny."
  }
}
