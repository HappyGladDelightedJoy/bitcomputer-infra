output "replication_task_arn" {
  value = try(aws_dms_replication_task.failback[0].replication_task_arn, null)
}
output "replication_instance_arn" {
  value = try(aws_dms_replication_instance.failback[0].replication_instance_arn, null)
}
output "security_group_id" {
  value = try(aws_security_group.failback[0].id, null)
}

output "source_endpoint_arn" {
  value = try(aws_dms_endpoint.source[0].endpoint_arn, null)
}

output "target_endpoint_arn" {
  value = try(aws_dms_endpoint.target[0].endpoint_arn, null)
}
