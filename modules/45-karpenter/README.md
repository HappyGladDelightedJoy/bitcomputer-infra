# 45-karpenter

eksctl로 생성한 Private EKS Cluster에서 Karpenter를 실행하는 데 필요한 AWS
리소스를 생성한다. 이 모듈은 EKS Cluster나 Helm Release를 생성하지 않는다.

## 만드는 것

```text
Controller IAM Role       karpenter/karpenter ServiceAccount용 IRSA
Node IAM Role             Karpenter EC2 Node 권한
Node Instance Profile     EC2NodeClass에서 직접 참조
EKS Access Entry          Node Role의 Cluster 인증
SQS Queue                 EC2 Interruption Event 수신
EventBridge Rule 5개      Health · Spot · Rebalance · State · Capacity Reservation
세션 로그 쓰기 정책       조건부 Node Role 인라인 정책 (enable_session_logging)
```

## 적용 조건

EKS 생성 전에는 `enable_karpenter = false`, eksctl로 Cluster와 OIDC Provider를
생성한 뒤에는 `true`로 설정한다.

NAT와 IAM Endpoint가 없으므로 EC2NodeClass는 Terraform이 미리 생성한
`node_instance_profile_name`을 사용한다.

Karpenter Helm 값에는 다음 설정이 필요하다.

```yaml
settings:
  isolatedVPC: true
  interruptionQueue: <interruption_queue_name>
```

Private App Subnet과 EKS Cluster Security Group에는 다음 Discovery Tag가 필요하다.

```text
karpenter.sh/discovery = <cluster_name>
```

Private App Subnet 태그는 `10-network`가 관리하고, 이 모듈은 EKS 생성 후
Cluster Security Group에 태그를 추가한다.

## Session Manager 세션 로그

`enable_session_logging`의 기본값은 `false`다. prod 루트는 `enable_observability_pipeline`을
넘기고, `40-platform`의 `session_log_group_arn` 출력을 함께 넘긴다(켰는데 비어 있으면
plan이 실패한다). `enable_karpenter`도 켜져 있어야 정책이 생긴다.

```text
정책 이름    <name_prefix>-karpenter-node-session-logs
쓰기 액션    logs:CreateLogStream · logs:PutLogEvents · logs:DescribeLogStreams (세션 로그 그룹 한정)
조회 액션    logs:DescribeLogGroups
출력         node_session_log_policy_name (비활성 시 null)
```

노드 역할에는 `AmazonSSMManagedInstanceCore`가 붙어 있어 노드도 Session Manager 대상이다.
`40-platform`의 기본 설정 문서는 계정·리전 공용이라 노드로 여는 세션도 CloudWatch로
스트리밍하려 한다. 쓰기 권한이 없으면 SSM Agent는 경고만 남기고 기록 없이 세션을 연다.
그래서 Bastion과 같은 권한을 같은 플래그로 붙인다.

eksctl이 만드는 `system` 관리형 노드그룹 역할은 이 모듈 밖이라 덮지 않는다. 그 노드로 연
세션은 기록되지 않는다. 운영자의 `ssm:StartSession` 대상을 Bastion으로 좁히는 권고는
`40-platform/README.md`의 'Session Manager 세션 로그'를 본다.
