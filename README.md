# bitcomputer-infra

BitComputer EMR 의 Terraform. 설계 근거는 앱 레포의 `Docs/09`~`13` 에 있다.

이 레포는 **AWS 자원만** 만든다. 쿠버네티스 자원은
[bitcomputer-gitops](https://github.com/HappyGladDelightedJoy/bitcomputer-gitops) 가,
클러스터 자체는 `eksctl` 이 만든다.

---

## 확정된 것

```
프로젝트    emr-platform
환경        prod / dev
리전        ap-northeast-2          CloudFront·WAF·ACM 만 us-east-1
AZ         a · b · c               AmazonMQ 클러스터가 3 AZ 를 요구한다
VPC        prod 10.0.0.0/16        dev 10.1.0.0/16
서브넷      private app x3 + private data x3.  public 없음
NAT        없음. AWS 서비스는 VPC Endpoint 로 연결
```

### 사이징

| 자원 | 값 |
|---|---|
| RDS MySQL | `db.t3.medium`, gp3 20GiB, Multi-AZ, 백업 7일 |
| ElastiCache | `cache.t3.medium` |
| AmazonMQ | RabbitMQ 4.2, `mq.m7g.medium` x3 (클러스터) |
| Bastion | `t3.medium`, gp3 20GB, Amazon Linux 2023 |

---

## Terraform 이 만들지 않는 것

| 자원 | 누가 | 이유 |
|---|---|---|
| EKS 클러스터·노드그룹 | `eksctl` | IRSA·애드온을 훨씬 적은 코드로 처리 |
| ALB · 리스너 · 타깃그룹 | AWS LB 컨트롤러 | 컨트롤러가 만들고 소유한다 |
| ASG | EKS 관리형 노드그룹 | 노드그룹이 ASG 를 직접 만든다 |
| EBS 볼륨 | EBS CSI + PVC | 정적 생성은 파드를 AZ·노드에 못 박는다 |

> **`kubernetes` / `helm` provider 를 넣지 않는다.** 넣는 순간 "존재하지 않는
> 클러스터를 참조하는 plan" 순환이 생긴다.

---

## 구조

```
00-bootstrap/          state 버킷과 GH Actions OIDC 역할. 로컬 state
environments/
  prod/                루트 모듈. 여기서 apply 한다
  dev/
modules/
  10-network/          VPC · 서브넷 · 라우팅 · IGW
  15-vpc-endpoints/    S3 Gateway · Interface Endpoint · Endpoint SG
  20-security/         SG · IAM · KMS · ACM · WAF
  30-data/             RDS · EFS · S3 x2 · ElastiCache · AmazonMQ · AWS Backup
  40-platform/         Bastion · CloudFront · WAF Association
  50-app/              Terraform 자원 없음 (gitops 레포 담당)
```

**숫자 접두사는 실행 순서가 아니다.** Terraform 은 의존성 그래프를 계산한다.
사람이 코드를 찾고 구축 순서를 이해하기 쉽게 만드는 용도다.

State 는 **환경당 하나**다. 모듈 번호는 state 경계가 아니라 코드 정리용이다.

```
s3://emr-platform-tfstate-<account-id>/prod/main/terraform.tfstate
s3://emr-platform-tfstate-<account-id>/dev/main/terraform.tfstate
잠금  S3 네이티브 락 (use_lockfile). DynamoDB 불필요
```

---

## 구축 순서

```
00-bootstrap
→ 10-network 최소 기반
→ 15-vpc-endpoints Private AWS 서비스 연결
→ 20-security 최소 SG/IAM
→ 40-platform Bastion 우선
→ 30-data
→ eksctl EKS (privateCluster, skipEndpointCreation)
→ helm ArgoCD 1회 + root-app
→ ArgoCD: ESO, Gateway API CRD, AWS LB 컨트롤러
→ Gateway / HTTPRoute / Service
→ 컨트롤러가 Private ALB 를 만든다
→ 40-platform CloudFront VPC Origin · CDN · WAF Association
```

**마지막 단계가 Gateway 에 의존한다.** CloudFront Origin 에 ALB 가 필요한데
그것은 Gateway 가 만든다. **한 번에 `terraform apply` 하면 실패한다.**

각 단계에서 이 절차를 반복한다.

```bash
terraform fmt -recursive
terraform validate
terraform plan -out=<단계명>.tfplan
terraform show -no-color <단계명>.tfplan
terraform apply <단계명>.tfplan
terraform plan
```

마지막 `terraform plan` 은 `No changes` 여야 한다. `-target` 을 반복 사용하지
않고 루트 모듈에 자식 모듈을 하나씩 추가하는 방식으로 진행한다.

---

## 삭제 순서

**정확히 역순이다.**

```
Gateway · HTTPRoute · Service 삭제  (컨트롤러가 ALB 를 회수한다)
→ CloudFront VPC Origin 삭제
→ eksctl delete cluster
→ terraform destroy
```

ALB 가 살아 있는 채로 서브넷을 지우면 ENI 의존 때문에 **오래 매달린 뒤
실패한다.**

---

## 자주 빠뜨리는 것

**서브넷 EKS 태그.** `eksctl` 에 기존 서브넷을 넘기면 **태그를 추가하지 않는다.**
없으면 LB 컨트롤러가 서브넷을 못 찾고, **클러스터를 다 만든 뒤 Gateway 가 안 뜨는
형태로** 드러난다.

```
private app  kubernetes.io/role/internal-elb = 1
```

public 서브넷이 없으므로 `kubernetes.io/role/elb` 태그도 없다.

**IGW는 CloudFront VPC Origin 조건 때문에 필수다.** VPC에 부착만 하고
Private Route Table에는 IGW를 향하는 인터넷 기본 경로를 만들지 않는다.
따라서 Private Subnet의 외부 인터넷 통신에는 사용되지 않는다.

**SG 순환 참조.** 클러스터 SG 는 `eksctl` 이, RDS SG 는 Terraform 이 만든다.
Terraform 이 클러스터 SG ID 를 참조하면 순환이 생기므로 **소스를 private app
서브넷 CIDR 로 준다.**

**AWS Backup 대상 태그.** ArangoDB 의 EBS 볼륨은 PVC 가 동적으로 만들어 볼륨 ID 를
Terraform 이 모른다. StorageClass 의 `tagSpecification` 과 AWS Backup selection
조건이 **같은 태그**여야 한다. 어긋나면 백업 계획은 만들어지는데 대상이 0건이 되고,
콘솔에서 초록으로 보이므로 **복원할 때까지 모른다.**
