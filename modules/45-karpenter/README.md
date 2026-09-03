# 45-karpenter

## 만드는 것

```
10-data.tf              클러스터·OIDC Provider·계정·리전·파티션 조회
20-controller-role.tf   컨트롤러 IRSA 역할 (karpenter 네임스페이스의 karpenter SA)
30-node-role.tf         노드 역할 + 인스턴스 프로파일 + access entry
40-interruption.tf      SQS 인터럽션 큐 + EventBridge 규칙 4개
```

Karpenter 자체(컨트롤러 Pod, NodePool·EC2NodeClass 매니페스트)는 이 레포가
아니라 `bitcomputer-gitops`(ArgoCD Application)가 설치한다. 여기서는 그
컨트롤러가 필요로 하는 IAM만 만든다.

## 전체가 `count`로 꺼져 있다

```
enable_karpenter = false   # 기본값. 1차 apply(10~40 계층)
enable_karpenter = true    # eksctl로 클러스터를 만든 뒤 2차 apply
```

이유는 `10-data.tf`가 `data.aws_eks_cluster`로 클러스터를 조회하기 때문이다.
클러스터가 아직 없으면(1차 apply 시점) 이 데이터 소스가 실패한다. 그래서
이 모듈의 자원 전체를 `var.enable_karpenter ? 1 : 0`으로 묶었다.

`enable_karpenter = false`일 때 모든 출력은 `null`이다. 값을 쓰는 쪽
(`environments/prod/40-outputs.tf`, gitops의 `envs/prod/values.yaml`)은
1차 apply 뒤에는 `null`을, 2차 apply 뒤에 실제 값을 받는다.

## EC2NodeClass가 노드 역할이 아니라 인스턴스 프로파일을 쓴다

`15-vpc-endpoints`가 만드는 Interface Endpoint 목록에 `iam`이 없다 - 즉 이
클러스터의 노드에서는 IAM API를 호출할 경로가 없다(NAT도 없다). Karpenter
컨트롤러가 `EC2NodeClass.spec.role`(역할 이름)만 받으면 컨트롤러 자신이
런타임에 `iam:CreateInstanceProfile` 등을 불러 인스턴스 프로파일을
만드는데, 그 IAM 호출이 여기서는 막힌다.

그래서 `30-node-role.tf`가 인스턴스 프로파일을 **미리** 만들어 두고,
gitops 쪽 EC2NodeClass는 `spec.instanceProfile`(프로파일 이름)을 직접
쓴다 - `node_instance_profile_name` 출력을 그대로 값으로 넣는다.

컨트롤러 IAM 정책에는 인스턴스 프로파일 관련 문장(`iam:CreateInstanceProfile`
등)이 여전히 들어 있다. Karpenter 공식 정책 원본을 그대로 옮겼기 때문이고,
지금 구성에서는 호출될 일이 없어 무해하다.

## 컨트롤러 IAM 정책의 출처

`20-controller-role.tf`의 정책은 Karpenter v1.14.1 공식
[getting-started CloudFormation](https://raw.githubusercontent.com/aws/karpenter-provider-aws/v1.14.1/website/content/en/preview/getting-started/getting-started-with-karpenter/cloudformation.yaml)의
`KarpenterControllerNodeLifecyclePolicy` · `IAMIntegrationPolicy` ·
`EKSIntegrationPolicy` · `InterruptionPolicy` · `ZonalShiftPolicy` ·
`ResourceDiscoveryPolicy` 6개를 그대로 옮긴 것이다. 원본은 관리형 정책
6개로 나누지만 여기서는 역할 하나에 인라인 정책 하나로 합쳤다(내용은
동일, 계정의 역할당 관리형 정책 개수 예산만 아낀다).

`karpenter.sh/nodepool` 태그 조건과 `kubernetes.io/cluster/<cluster_name> = owned`
조건은 원본 그대로다 - Karpenter가 만들지 않은 EC2 자원까지 건드리지
못하게 막는 장치이므로 걷어내지 않는다.

`iam:PassRole`은 `30-node-role.tf`가 만든 노드 역할 ARN 하나로만 좁혔다.

## 인터럽션 큐

큐 이름 = `cluster_name`(예: `emr-platform-prod`). Karpenter Helm 차트의
`settings.interruptionQueue` 관례다. EventBridge 규칙 4개
(`aws.health` Scheduled Change, EC2 Spot Interruption Warning, EC2 Instance
Rebalance Recommendation, EC2 Instance State-change Notification)가 모두
이 큐로 보낸다.

## access entry가 필요한 이유

`eksctl/cluster-prod.yaml`의 `accessConfig.authenticationMode`가
`API_AND_CONFIG_MAP`이다. 새로 만드는 노드 역할이 클러스터에 join하려면
`aws-auth` ConfigMap을 손으로 편집하거나 EKS Access Entry API 둘 중
하나를 써야 하는데, 여기서는 API 쪽(`aws_eks_access_entry`,
`type = EC2_LINUX`)을 쓴다.
