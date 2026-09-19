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
  mock_data "aws_availability_zones" {
    defaults = {
      names    = ["ap-northeast-2a", "ap-northeast-2b", "ap-northeast-2c", "ap-northeast-2d"]
      zone_ids = ["apne2-az1", "apne2-az2", "apne2-az3", "apne2-az4"]
    }
  }
  mock_data "aws_iam_openid_connect_provider" {
    defaults = {
      arn = "arn:aws:iam::123456789012:oidc-provider/oidc.eks.ap-northeast-2.amazonaws.com/id/EXAMPLE"
      url = "oidc.eks.ap-northeast-2.amazonaws.com/id/EXAMPLE"
    }
  }
  mock_data "aws_cloudwatch_log_group" {
    defaults = { name = "/aws/eks/emr-test-prod/cluster" }
  }
  # 토픽은 이름으로 읽기만 하는 자원이라 mock 이 임의 문자열을 arn 에 채우면
  # 알람의 alarm_actions/ok_actions 가 ARN 형식 검증에 걸린다. 고정값을 둔다.
  mock_data "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:ap-northeast-2:123456789012:emr-test-prod-observability-alarms" }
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
  enable_datadog_privatelink      = false
  enable_observability_pipeline   = false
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
      module.platform.cloudfront_distribution_id == null &&
      module.karpenter.node_session_log_policy_name == null
    )
    error_message = "The prod root must forward cluster-phase flags and its outputs to GitOps."
  }
}

run "first_plan_accepts_subnets_that_do_not_exist_yet" {
  command = plan
  assert {
    condition = (
      module.karpenter.node_instance_profile_name == null &&
      module.platform.cloudfront_distribution_id == null &&
      length(module.vpc_endpoints.datadog_privatelink_endpoint_ids) == 0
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

run "prod_selects_datadog_subnets_by_zone_id_before_they_exist" {
  command = plan
  variables {
    enable_datadog_privatelink = true
  }
  assert {
    condition = (
      length(module.vpc_endpoints.datadog_privatelink_endpoint_ids) == 4 &&
      length(module.vpc_endpoints.datadog_privatelink_subnet_ids) == 2
    )
    error_message = "Prod must pass its AZ names so Datadog endpoints plan in apne2-az1/az3 subnets on a fresh VPC."
  }
}

run "foundation_plan_leaves_observability_off" {
  command = plan
  assert {
    condition = (
      output.observability_alarm_topic_arn == null &&
      output.datadog_integration_role_arn == null &&
      output.datadog_secret_name == null &&
      output.observability_db_secret_name == null &&
      output.datadog_firehose_secret_arns == null &&
      length(module.observability.log_metric_names) == 0
    )
    error_message = "With the pipeline flag off, prod must not plan any observability resource."
  }
}

run "observability_sources_are_absent_until_the_pipeline_flag" {
  command = plan
  assert {
    condition = (
      module.network.flow_log_group_name == null &&
      module.data.cloudtrail_log_group_name == null &&
      module.platform.session_log_group_name == null &&
      module.data.redis_slow_log_group_name == null
    )
    error_message = "With enable_observability_pipeline=false the live prod plan must add no log sources."
  }
}

run "observability_pipeline_enables_every_foundation_log_source" {
  command = plan
  variables {
    enable_observability_pipeline = true
  }
  assert {
    condition = (
      module.network.flow_log_group_name == "/aws/vpc/emr-test-prod/flow-logs-reject" &&
      module.data.cloudtrail_log_group_name == "/aws/cloudtrail/emr-test-prod-management" &&
      module.platform.session_log_group_name == "/aws/ssm/emr-test-prod/sessions" &&
      module.data.redis_slow_log_group_name == "/aws/vendedlogs/elasticache/emr-test-prod-redis/slow-log" &&
      contains(module.observability.log_metric_names, "VpcFlowReject") &&
      contains(module.observability.log_metric_names, "CloudTrailAccessDenied") &&
      contains(module.observability.log_metric_names, "RedisSlowLogEntries")
    )
    error_message = "The pipeline flag must reach network, data and platform without a cluster and feed their groups to the filters."
  }
}

run "pipeline_adds_eks_filters_only_in_the_cluster_phase" {
  command = plan
  variables {
    enable_observability_pipeline = true
  }
  assert {
    condition = (
      output.datadog_secret_name == "emr-test/prod/datadog" &&
      contains(module.observability.log_metric_names, "RdsSlowQueries") &&
      !contains(module.observability.log_metric_names, "EksAuditForbidden")
    )
    error_message = "Foundation observability must use prod secret names and must not touch the absent EKS log group."
  }
}

run "cluster_phase_adds_eks_control_plane_filters" {
  command = plan
  variables {
    enable_observability_pipeline = true
    enable_karpenter              = true
    enable_bastion_cluster_access = true
  }
  assert {
    condition     = contains(module.observability.log_metric_names, "EksAuditForbidden")
    error_message = "The cluster phase must add filters on the EKS control plane log group."
  }
  assert {
    condition     = module.karpenter.node_session_log_policy_name == "emr-test-prod-karpenter-node-session-logs"
    error_message = "The pipeline flag must also let Karpenter nodes write session logs, or their sessions go unrecorded."
  }
}

run "pipeline_sends_data_alarms_to_its_topic" {
  command = plan
  variables {
    enable_observability_pipeline = true
    enable_data_alarms            = true
    data_alarm_actions            = ["arn:aws:sns:ap-northeast-2:123456789012:ops"]
  }
  override_module {
    target = module.observability
    outputs = {
      alarm_topic_arn = "arn:aws:sns:ap-northeast-2:123456789012:emr-test-prod-observability-alarms"
    }
  }
  assert {
    condition = (
      output.observability_alarm_topic_arn == "arn:aws:sns:ap-northeast-2:123456789012:emr-test-prod-observability-alarms" &&
      output.datadog_integration_role_arn == null
    )
    error_message = "Data alarms and the observability topic must plan together without a cycle."
  }
  assert {
    # override 값이 루트 출력으로 돌아오는 것만으로는 배선을 보지 못한다. module.data 가
    # 받은 목록에 입력 ARN 과 관측 토픽이 둘 다 있는지 직접 본다.
    condition = (
      length(module.data.data_alarm_actions) == 2 &&
      contains(module.data.data_alarm_actions, "arn:aws:sns:ap-northeast-2:123456789012:ops") &&
      contains(module.data.data_alarm_actions, "arn:aws:sns:ap-northeast-2:123456789012:emr-test-prod-observability-alarms")
    )
    error_message = "With the pipeline on, data alarms must notify both the given actions and the observability topic."
  }
}

run "data_alarms_keep_their_actions_without_the_pipeline" {
  command = plan
  variables {
    enable_data_alarms = true
    data_alarm_actions = ["arn:aws:sns:ap-northeast-2:123456789012:ops"]
  }
  assert {
    condition     = module.data.data_alarm_actions == tolist(["arn:aws:sns:ap-northeast-2:123456789012:ops"])
    error_message = "With the pipeline off, data alarms must notify exactly the given actions."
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
