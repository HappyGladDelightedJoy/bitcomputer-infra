# enable_karpenter = false면 이 모듈의 자원이 하나도 없다.
# one(...)이 빈 리스트에 대해 null을 돌려주므로, 값을 채우기 전에 disable
# 상태에서 참조하는 쪽(environments/prod/40-outputs.tf 등)이 에러 없이
# null을 받는다.

output "controller_role_arn" {
  description = "Karpenter 컨트롤러 IRSA 역할 ARN. enable_karpenter=false면 null"
  value       = try(one(aws_iam_role.karpenter_controller[*].arn), null)
}

output "node_role_arn" {
  description = "Karpenter가 띄우는 노드의 IAM 역할 ARN. enable_karpenter=false면 null"
  value       = try(one(aws_iam_role.karpenter_node[*].arn), null)
}

output "node_instance_profile_name" {
  description = "EC2NodeClass.spec.instanceProfile에 넣을 인스턴스 프로파일 이름. enable_karpenter=false면 null"
  value       = try(one(aws_iam_instance_profile.karpenter_node[*].name), null)
}

output "interruption_queue_name" {
  description = "Karpenter Helm values의 settings.interruptionQueue에 넣을 SQS 큐 이름(= cluster_name). enable_karpenter=false면 null"
  value       = try(one(aws_sqs_queue.karpenter_interruption[*].name), null)
}
