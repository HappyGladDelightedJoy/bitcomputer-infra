output "service_account_emails" { value = { for key, account in google_service_account.workload : key => account.email } }
output "bastion_roles" { value = [for grant in google_project_iam_member.bastion : grant.role] }
output "node_act_as_role" { value = google_service_account_iam_member.bastion_node_act_as.role }
output "workload_identity_binding_count" { value = length(google_service_account_iam_member.workload_identity) }
output "bastion_operations_permissions" {
  value = var.bastion_iam_profile == "operations" ? google_project_iam_custom_role.bastion_operations[0].permissions : []
}
