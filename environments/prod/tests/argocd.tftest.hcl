mock_provider "aws" {
  mock_data "aws_caller_identity" { defaults = { account_id = "123456789012" } }
  mock_data "aws_region" { defaults = { region = "ap-northeast-2" } }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
}

variables {
  name_prefix  = "emr-test"
  common_tags  = { Environment = "test" }
  cluster_name = "emr-test"
}

run "capability_role_can_be_prepared_before_its_access_entry_exists" {
  command = plan
  module { source = "../../modules/47-argocd" }
  assert {
    condition     = length(aws_eks_access_policy_association.argocd_capability) == 0
    error_message = "Do not associate policies before AWS creates the capability access entry."
  }
}

run "delivery_phase_grants_the_active_capability_cluster_access" {
  command = plan
  module { source = "../../modules/47-argocd" }
  variables { enable_cluster_access = true }
  assert {
    condition = (
      length(aws_eks_access_policy_association.argocd_capability) == 1 &&
      aws_eks_access_policy_association.argocd_capability[0].cluster_name == "emr-test"
    )
    error_message = "An active capability must receive access to the intended cluster."
  }
}
