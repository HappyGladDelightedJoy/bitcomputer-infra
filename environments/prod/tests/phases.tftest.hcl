# AWS data/provider calls are mocked. Resource IDs stay unknown at plan time,
# so this also catches for_each keys that incorrectly depend on newly created IDs.
mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "123456789012" }
  }
  mock_data "aws_partition" {
    defaults = { partition = "aws", dns_suffix = "amazonaws.com" }
  }
  mock_data "aws_region" {
    defaults = { name = "ap-northeast-2", region = "ap-northeast-2" }
  }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
  mock_data "aws_ami" {
    defaults = { id = "ami-0123456789abcdef0", tags = { Role = "bastion" } }
  }
  mock_data "aws_eks_cluster" {
    defaults = {
      identity   = [{ oidc = [{ issuer = "https://oidc.eks.ap-northeast-2.amazonaws.com/id/EXAMPLE" }] }]
      vpc_config = [{ cluster_security_group_id = "sg-11111111" }]
    }
  }
  mock_data "aws_iam_openid_connect_provider" {
    defaults = {
      arn = "arn:aws:iam::123456789012:oidc-provider/oidc.eks.ap-northeast-2.amazonaws.com/id/EXAMPLE"
      url = "oidc.eks.ap-northeast-2.amazonaws.com/id/EXAMPLE"
    }
  }
}
mock_provider "aws" { alias = "us_east_1" }
mock_provider "random" {}

variables {
  bastion_ami_id                  = "ami-0123456789abcdef0"
  project_name                    = "emr-test"
  environment                     = "prod"
  region                          = "ap-northeast-2"
  eks_cluster_name                = "emr-test-prod"
  enable_karpenter                = false
  enable_bastion_cluster_access   = false
  enable_argocd_cluster_access    = false
  enable_cloudfront               = false
  enable_cloudwatch_observability = false
  alb_arn                         = ""
  domain_name                     = ""
  vpc_cidr                        = "10.0.0.0/16"
  private_app_subnet_cidrs        = ["10.0.10.0/24", "10.0.20.0/24", "10.0.30.0/24"]
  private_data_subnet_cidrs       = ["10.0.110.0/24", "10.0.120.0/24", "10.0.130.0/24"]
}

run "prod_wires_cluster_phase_without_enabling_edge" {
  command = plan
  variables {
    enable_karpenter              = true
    enable_bastion_cluster_access = true
  }
  assert {
    condition = (
      output.karpenter_node_instance_profile_name == "emr-test-prod-karpenter-node" &&
      output.karpenter_interruption_queue_name == "emr-test-prod" &&
      module.platform.cloudfront_distribution_id == null
    )
    error_message = "The prod root must forward cluster-phase flags and its outputs to GitOps."
  }
}

run "first_plan_accepts_subnets_that_do_not_exist_yet" {
  command = plan
  assert {
    condition = (
      module.karpenter.node_instance_profile_name == null &&
      module.platform.cloudfront_distribution_id == null
    )
    error_message = "Foundation must plan before the EKS cluster and ALB exist."
  }
}

run "prod_forwards_reconciled_database_inputs" {
  command = plan
  variables {
    rds_engine_version         = "8.0.43"
    rds_parameter_group_family = "mysql8.0"
    rds_db_name                = "prodintegration"
  }
  assert {
    condition     = module.data.rds_db_name == "prodintegration" && module.data.topology.rds_multi_az
    error_message = "Prod must forward explicit family and database inputs while preserving its Multi-AZ topology."
  }
}

run "the_contract_records_the_mq_log_group_the_scripts_discovered" {
  command = plan
  variables {
    mq_log_group_name = "/aws/amazonmq/broker/b-11111111-1111-1111-1111-111111111111/general"
  }
  override_resource {
    target          = module.data.aws_mq_broker.main
    override_during = plan
    values = {
      id        = "b-11111111-1111-1111-1111-111111111111"
      instances = [{ endpoints = ["amqps://mq.example:5671"], console_url = "https://mq.example" }]
    }
  }
  # The import reads a group the mocked provider cannot serve; the override stands in for it.
  override_resource {
    target          = module.data.aws_cloudwatch_log_group.mq_general
    override_during = plan
    values = {
      name = "/aws/amazonmq/broker/b-11111111-1111-1111-1111-111111111111/general"
    }
  }
  assert {
    condition = (
      output.deployment_contract.mq_log_group_name == module.data.mq_general_log_group &&
      module.data.mq_general_log_group == "/aws/amazonmq/broker/${module.data.mq_broker_id}/general"
    )
    error_message = "A later run must read the import back out of the contract, so the contract has to carry it."
  }
}

run "an_empty_import_is_recorded_as_an_empty_contract_entry" {
  command = plan
  assert {
    condition     = output.deployment_contract.mq_log_group_name == ""
    error_message = "Before the broker writes its log group the contract must record no import."
  }
}

run "a_log_group_that_is_not_a_broker_general_group_is_refused" {
  command = plan
  variables {
    mq_log_group_name = "/aws/rds/instance/emr-test-prod-rds/error"
  }
  expect_failures = [var.mq_log_group_name]
}
