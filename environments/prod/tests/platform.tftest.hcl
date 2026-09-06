# Only provider responses are mocked; the module's output expressions are real.
mock_provider "aws" {
  override_during = plan

  mock_data "aws_ssm_parameter" {
    defaults = { value = "ami-0123456789abcdef0" }
  }
  mock_resource "aws_instance" {
    defaults = {
      id         = "i-0123456789abcdef0"
      private_ip = "10.20.10.25"
    }
  }
  mock_data "aws_lb" {
    defaults = { dns_name = "internal-emr-test.ap-northeast-2.elb.amazonaws.com" }
  }
  mock_data "aws_eks_cluster" {
    defaults = { vpc_config = [{ cluster_security_group_id = "sg-22222222" }] }
  }
}

variables {
  name_prefix                   = "emr-test"
  common_tags                   = { Environment = "test" }
  bastion_subnet_id             = "subnet-0123456789abcdef0"
  bastion_security_group_id     = "sg-0123456789abcdef0"
  bastion_instance_profile_name = "emr-test-bastion"
  cluster_name                  = "emr-test"
  bastion_role_arn              = "arn:aws:iam::123456789012:role/emr-test-bastion"
  waf_web_acl_arn               = "arn:aws:wafv2:us-east-1:123456789012:global/webacl/test/11111111-1111-1111-1111-111111111111"
}

run "foundation_does_not_require_cluster_or_alb" {
  command = plan
  module { source = "../../modules/40-platform" }
  assert {
    condition = (
      length(aws_eks_access_entry.bastion) == 0 &&
      length(data.aws_eks_cluster.bastion) == 0 &&
      length(aws_vpc_security_group_ingress_rule.bastion_to_cluster_api) == 0 &&
      length(aws_cloudfront_distribution.this) == 0 &&
      length(data.aws_lb.this) == 0
    )
    error_message = "Foundation must not create cluster access or look up an ALB."
  }
}

run "cluster_access_can_be_enabled_before_edge" {
  command = plan
  module { source = "../../modules/40-platform" }
  variables { enable_bastion_cluster_access = true }
  assert {
    condition = (
      length(aws_eks_access_entry.bastion) == 1 &&
      length(aws_eks_access_policy_association.bastion) == 1 &&
      length(aws_cloudfront_distribution.this) == 0
    )
    error_message = "Bastion cluster access must be independent of edge rollout."
  }
  assert {
    condition = (
      aws_vpc_security_group_ingress_rule.bastion_to_cluster_api[0].security_group_id == "sg-22222222" &&
      aws_vpc_security_group_ingress_rule.bastion_to_cluster_api[0].referenced_security_group_id == "sg-0123456789abcdef0" &&
      aws_vpc_security_group_ingress_rule.bastion_to_cluster_api[0].ip_protocol == "tcp" &&
      aws_vpc_security_group_ingress_rule.bastion_to_cluster_api[0].from_port == 443 &&
      aws_vpc_security_group_ingress_rule.bastion_to_cluster_api[0].to_port == 443
    )
    error_message = "EKS authorization alone is insufficient: the private API must accept TCP/443 from the Bastion SG."
  }
}

run "edge_requires_an_existing_alb" {
  command = plan
  module { source = "../../modules/40-platform" }
  variables { enable_cloudfront = true }
  expect_failures = [var.alb_arn]
}

run "edge_uses_the_aws_managed_no_cache_policy_for_patient_requests" {
  command = plan
  module { source = "../../modules/40-platform" }
  variables {
    enable_cloudfront = true
    alb_arn           = "arn:aws:elasticloadbalancing:ap-northeast-2:123456789012:loadbalancer/app/emr-test/0123456789abcdef"
  }
  assert {
    # AWS's published Managed-CachingDisabled policy, independently verified.
    condition     = aws_cloudfront_distribution.this[0].default_cache_behavior[0].cache_policy_id == "4135ea2d-6df8-44a3-9df3-4b5a84be39ad"
    error_message = "Patient requests must use AWS Managed-CachingDisabled, with its real policy ID."
  }
}

run "connection_output_returns_private_ip_not_instance_id" {
  command = plan
  module { source = "../../modules/40-platform" }

  assert {
    condition     = output.bastion_private_ip == "10.20.10.25"
    error_message = "Bastion connection output must return its private IP, not its EC2 ID."
  }
}

run "offline_bastion_bundle_is_verified_before_installation" {
  command = plan
  module { source = "../../modules/40-platform" }
  variables {
    bastion_tools_bundle = {
      key    = "bastion/tools-v1.tar.gz"
      sha256 = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    }
  }
  assert {
    condition = (
      length(aws_ssm_association.bastion_tools) == 1 &&
      jsondecode(aws_ssm_document.bastion_tools.content).mainSteps[0].action == "aws:downloadContent" &&
      jsondecode(aws_ssm_document.bastion_tools.content).mainSteps[0].inputs.sourceType == "S3" &&
      endswith(jsondecode(aws_ssm_document.bastion_tools.content).mainSteps[0].inputs.destinationPath, "/") &&
      strcontains(join("\n", jsondecode(aws_ssm_document.bastion_tools.content).mainSteps[1].inputs.runCommand), "sha256sum -c")
    )
    error_message = "Bastion must download its bundle from S3 and verify the pinned digest before running installers."
  }
}


run "edge_delivers_selected_access_fields_to_s3_in_us_east_1" {
  command = plan
  module { source = "../../modules/40-platform" }
  variables {
    enable_cloudfront  = true
    enable_access_logs = true
    alb_arn            = "arn:aws:elasticloadbalancing:ap-northeast-2:123456789012:loadbalancer/app/emr-test/0123456789abcdef"
    logs_bucket_arn    = "arn:aws:s3:::emr-test-logs"
  }
  override_resource {
    target          = aws_cloudfront_distribution.this[0]
    override_during = plan
    values          = { arn = "arn:aws:cloudfront::123456789012:distribution/EXAMPLE" }
  }
  override_resource {
    target          = aws_cloudwatch_log_delivery_destination.cloudfront[0]
    override_during = plan
    values          = { arn = "arn:aws:logs:us-east-1:123456789012:delivery-destination:emr-test-cloudfront" }
  }
  assert {
    condition = (
      aws_cloudwatch_log_delivery_source.cloudfront[0].region == "us-east-1" &&
      aws_cloudwatch_log_delivery_destination.cloudfront[0].delivery_destination_configuration[0].destination_resource_arn == "arn:aws:s3:::emr-test-logs" &&
      aws_cloudwatch_log_delivery.cloudfront[0].region == "us-east-1" &&
      !contains(aws_cloudwatch_log_delivery.cloudfront[0].record_fields, "cs(Cookie)") &&
      !contains(aws_cloudwatch_log_delivery.cloudfront[0].record_fields, "cs-uri-query")
    )
    error_message = "CloudFront v2 must use the global control region and omit cookie/query fields."
  }
}

run "invalid_bundle_digest_cannot_trigger_installation" {
  command = plan
  module { source = "../../modules/40-platform" }
  variables {
    bastion_tools_bundle = { key = "bastion/tools.tar.gz", sha256 = "missing" }
  }
  expect_failures = [var.bastion_tools_bundle]
}
