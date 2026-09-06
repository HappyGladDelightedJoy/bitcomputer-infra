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
