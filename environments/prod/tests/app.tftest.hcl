mock_provider "aws" {
  mock_data "aws_eks_cluster" {
    defaults = { identity = [{ oidc = [{ issuer = "https://oidc.eks.ap-northeast-2.amazonaws.com/id/EXAMPLE" }] }] }
  }
  mock_data "aws_iam_openid_connect_provider" {
    defaults = {
      arn = "arn:aws:iam::123456789012:oidc-provider/oidc.eks.ap-northeast-2.amazonaws.com/id/EXAMPLE"
      url = "oidc.eks.ap-northeast-2.amazonaws.com/id/EXAMPLE"
    }
  }
}

variables {
  name_prefix     = "emr-test"
  common_tags     = { Environment = "test" }
  cluster_name    = "emr-test"
  xray_bucket_arn = "arn:aws:s3:::emr-test-xray"
}

run "foundation_grants_no_workload_s3_access" {
  command = plan
  module { source = "../../modules/50-app" }
  assert {
    condition     = length(aws_iam_role.s3) == 0 && length(data.aws_eks_cluster.this) == 0
    error_message = "Foundation must neither query an absent EKS cluster nor grant workload access."
  }
}

run "workload_trust_and_s3_prefixes_are_isolated" {
  command = plan
  module { source = "../../modules/50-app" }
  variables {
    enable_app_s3_access = true
    workload_s3_access = {
      corpus = {
        namespace       = "bitcomputer"
        service_account = "corpus-reader"
        read_prefixes   = ["corpus/", "models/"]
      }
    }
  }
  assert {
    condition = (
      jsondecode(aws_iam_role.s3["corpus"].assume_role_policy).Statement[0].Condition.StringEquals["oidc.eks.ap-northeast-2.amazonaws.com/id/EXAMPLE:sub"] == "system:serviceaccount:bitcomputer:corpus-reader" &&
      jsondecode(aws_iam_role.s3["corpus"].assume_role_policy).Statement[0].Condition.StringEquals["oidc.eks.ap-northeast-2.amazonaws.com/id/EXAMPLE:aud"] == "sts.amazonaws.com" &&
      toset(jsondecode(aws_iam_role_policy.s3["corpus"].policy).Statement[1].Resource) == toset(["arn:aws:s3:::emr-test-xray/corpus/*", "arn:aws:s3:::emr-test-xray/models/*"]) &&
      !strcontains(aws_iam_role_policy.s3["corpus"].policy, "s3:PutObject")
    )
    error_message = "Only the named ServiceAccount may assume a role that reads the configured prefixes."
  }
  assert {
    condition = alltrue([for request in [
      { prefix = "models/", allowed = true },
      { prefix = "models/sub/", allowed = true },
      { prefix = "models", allowed = false },
      { prefix = "models-private/", allowed = false },
      { prefix = "", allowed = false }
      ] : anytrue([for pattern in jsondecode(aws_iam_role_policy.s3["corpus"].policy).Statement[0].Condition.StringLike["s3:prefix"] :
        endswith(pattern, "*") ? startswith(request.prefix, trimsuffix(pattern, "*")) : request.prefix == pattern
      ]) == request.allowed
    ])
    error_message = "ListBucket must reject requests that could enumerate siblings outside models/."
  }
}

run "wildcard_prefixes_are_rejected" {
  command = plan
  module { source = "../../modules/50-app" }
  variables {
    workload_s3_access = {
      unsafe = { namespace = "bitcomputer", service_account = "reader", read_prefixes = ["*/"] }
    }
  }
  expect_failures = [var.workload_s3_access]
}
