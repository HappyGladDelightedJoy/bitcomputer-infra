# Only provider responses are mocked; the module's output expressions are real.
mock_provider "aws" {
  override_during = plan

  mock_data "aws_ami" {
    defaults = { id = "ami-0123456789abcdef0", tags = { Role = "bastion" } }
  }
  mock_resource "aws_instance" {
    defaults = {
      id         = "i-0123456789abcdef0"
      private_ip = "10.20.10.25"
    }
  }
  mock_data "aws_lb" {
    # main 의 40-platform 은 VPC Origin 대상이 internal ALB 인지 postcondition 으로
    # 검사한다. mock 기본값은 무작위 문자열이라 두 필드를 명시해야 통과한다.
    defaults = {
      dns_name           = "internal-emr-test.ap-northeast-2.elb.amazonaws.com"
      internal           = true
      load_balancer_type = "application"
    }
  }
  mock_data "aws_eks_cluster" {
    defaults = { vpc_config = [{ cluster_security_group_id = "sg-22222222" }] }
  }
  mock_data "aws_route53_zone" {
    defaults = { zone_id = "Z0000000000000000000" }
  }
}

variables {
  bastion_ami_id                = "ami-0123456789abcdef0"
  name_prefix                   = "emr-test"
  common_tags                   = { Environment = "test" }
  bastion_subnet_id             = "subnet-0123456789abcdef0"
  bastion_security_group_id     = "sg-0123456789abcdef0"
  bastion_instance_profile_name = "emr-test-bastion"
  bastion_role_arn              = "arn:aws:iam::123456789012:role/emr-test-bastion"
  waf_web_acl_arn               = "arn:aws:wafv2:us-east-1:123456789012:global/webacl/test/11111111-1111-1111-1111-111111111111"
}

run "foundation_does_not_require_cluster_or_alb" {
  command = plan
  module { source = "../../modules/40-platform" }
  assert {
    condition = (
      length(aws_cloudfront_distribution.this) == 0 &&
      length(data.aws_lb.this) == 0
    )
    error_message = "Foundation must not create the edge or look up an ALB."
  }
}

run "the_custom_domain_record_follows_the_new_distribution" {
  command = plan
  module { source = "../../modules/40-platform" }
  variables {
    enable_cloudfront   = true
    alb_arn             = "arn:aws:elasticloadbalancing:ap-northeast-2:123456789012:loadbalancer/app/internal/123"
    acm_certificate_arn = "arn:aws:acm:us-east-1:123456789012:certificate/11111111-1111-1111-1111-111111111111"
    domain_name         = "*.example.test"
    dns_zone_name       = "example.test"
    dns_record_name     = "www.example.test"
  }
  assert {
    condition = (
      length(aws_route53_record.cloudfront) == 1 &&
      aws_route53_record.cloudfront[0].type == "CNAME" &&
      aws_route53_record.cloudfront[0].ttl == 300 &&
      aws_route53_record.cloudfront[0].allow_overwrite == true
    )
    error_message = "Edge must point the custom domain at the distribution this build created."
  }
}

run "a_record_name_outside_the_zone_is_refused" {
  command = plan
  module { source = "../../modules/40-platform" }
  variables {
    enable_cloudfront   = true
    alb_arn             = "arn:aws:elasticloadbalancing:ap-northeast-2:123456789012:loadbalancer/app/internal/123"
    acm_certificate_arn = "arn:aws:acm:us-east-1:123456789012:certificate/11111111-1111-1111-1111-111111111111"
    domain_name         = "*.example.test"
    dns_zone_name       = "example.test"
    dns_record_name     = "www.other.test"
  }
  expect_failures = [aws_route53_record.cloudfront]
}

run "no_zone_name_means_no_record" {
  command = plan
  module { source = "../../modules/40-platform" }
  variables {
    enable_cloudfront   = true
    alb_arn             = "arn:aws:elasticloadbalancing:ap-northeast-2:123456789012:loadbalancer/app/internal/123"
    acm_certificate_arn = "arn:aws:acm:us-east-1:123456789012:certificate/11111111-1111-1111-1111-111111111111"
    domain_name         = "*.example.test"
  }
  assert {
    condition = (
      length(aws_route53_record.cloudfront) == 0 &&
      length(data.aws_route53_zone.this) == 0
    )
    error_message = "A build without a zone name must not touch DNS."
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

run "bastion_boots_the_pinned_baked_image" {
  command = plan
  module { source = "../../modules/40-platform" }
  assert {
    # mock 의 id 가 변수와 같아서 ami 값만 비교하면 image-id 필터가 빠져도 통과한다.
    # 조회 조건이 변수로 고정한 ID 인지 필터를 직접 확인한다.
    condition = (
      aws_instance.bastion.ami == data.aws_ami.bastion.id &&
      data.aws_ami.bastion.owners == tolist(["self"]) &&
      anytrue([
        for f in data.aws_ami.bastion.filter :
        f.name == "image-id" && tolist(f.values) == tolist([var.bastion_ami_id])
      ])
    )
    error_message = "Bastion must boot the pinned AMI from this account, not the latest public AL2023."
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

run "a_malformed_ami_id_is_rejected" {
  command = plan
  module { source = "../../modules/40-platform" }
  variables {
    bastion_ami_id = "al2023-latest"
  }
  expect_failures = [var.bastion_ami_id]
}

run "an_image_not_baked_for_the_bastion_is_refused" {
  command = plan
  module { source = "../../modules/40-platform" }
  override_data {
    target = data.aws_ami.bastion
    values = { id = "ami-0123456789abcdef0", tags = { Role = "eks-node" } }
  }
  expect_failures = [data.aws_ami.bastion]
}

run "session_logging_leaves_account_preferences_untouched_by_default" {
  command = plan
  module { source = "../../modules/40-platform" }
  assert {
    condition = (
      length(aws_ssm_document.session_manager_preferences) == 0 &&
      length(aws_iam_role_policy.bastion_session_logs) == 0 &&
      output.session_log_group_name == null
    )
    error_message = "With the flag off the account-wide Session Manager preferences must stay untouched."
  }
}

run "session_logging_streams_to_a_group_only_the_bastion_role_can_write" {
  command = plan
  module { source = "../../modules/40-platform" }
  variables {
    enable_session_logging = true
    bastion_role_name      = "emr-test-bastion"
  }
  override_resource {
    target          = aws_cloudwatch_log_group.session[0]
    override_during = plan
    values          = { arn = "arn:aws:logs:ap-northeast-2:123456789012:log-group:/aws/ssm/emr-test/sessions" }
  }
  assert {
    condition = (
      aws_ssm_document.session_manager_preferences[0].name == "SSM-SessionManagerRunShell" &&
      aws_ssm_document.session_manager_preferences[0].document_type == "Session" &&
      jsondecode(aws_ssm_document.session_manager_preferences[0].content).inputs.cloudWatchLogGroupName == "/aws/ssm/emr-test/sessions" &&
      jsondecode(aws_ssm_document.session_manager_preferences[0].content).inputs.cloudWatchStreamingEnabled &&
      !jsondecode(aws_ssm_document.session_manager_preferences[0].content).inputs.cloudWatchEncryptionEnabled &&
      aws_cloudwatch_log_group.session[0].retention_in_days == 30
    )
    error_message = "Session Manager must stream to the named log group without requiring a KMS-encrypted group."
  }
  assert {
    condition = (
      aws_iam_role_policy.bastion_session_logs[0].role == "emr-test-bastion" &&
      jsondecode(aws_iam_role_policy.bastion_session_logs[0].policy).Statement[0].Resource == ["arn:aws:logs:ap-northeast-2:123456789012:log-group:/aws/ssm/emr-test/sessions:*"] &&
      !strcontains(aws_iam_role_policy.bastion_session_logs[0].policy, "logs:CreateLogGroup")
    )
    error_message = "The Bastion role may only write streams into the session log group."
  }
}

run "session_logging_requires_the_bastion_role" {
  command = plan
  module { source = "../../modules/40-platform" }
  variables { enable_session_logging = true }
  expect_failures = [var.bastion_role_name]
}
