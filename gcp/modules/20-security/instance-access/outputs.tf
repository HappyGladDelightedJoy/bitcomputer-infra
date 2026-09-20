output "operator_access" {
  value = {
    oslogin = { for member, grant in google_compute_instance_iam_member.oslogin : member => { instance = grant.instance_name, role = grant.role } }
    iap     = { for member, grant in google_iap_tunnel_instance_iam_member.ssh : member => { instance = grant.instance, role = grant.role, condition = grant.condition[0].expression } }
  }
}
