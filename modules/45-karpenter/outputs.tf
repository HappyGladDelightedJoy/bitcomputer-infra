output "controller_role_arn" {
  description = "Karpenter Controller ServiceAccount에 연결할 IRSA Role ARN"
  value       = one(aws_iam_role.karpenter_controller[*].arn)
}

output "node_role_arn" {
  description = "Karpenter가 생성하는 EC2 Node의 IAM Role ARN"
  value       = one(aws_iam_role.karpenter_node[*].arn)
}

output "node_instance_profile_name" {
  description = "EC2NodeClass spec.instanceProfile에 설정할 Instance Profile 이름"
  value       = one(aws_iam_instance_profile.karpenter_node[*].name)
}

output "interruption_queue_name" {
  description = "Karpenter Helm settings.interruptionQueue에 설정할 SQS Queue 이름"
  value       = one(aws_sqs_queue.karpenter_interruption[*].name)
}

output "interruption_queue_arn" {
  description = "Karpenter Interruption SQS Queue ARN"
  value       = one(aws_sqs_queue.karpenter_interruption[*].arn)
}

output "node_session_log_policy_name" {
  description = "노드 역할의 세션 로그 쓰기 인라인 정책 이름. 비활성 시 null"
  value       = one(aws_iam_role_policy.karpenter_node_session_logs[*].name)
}
