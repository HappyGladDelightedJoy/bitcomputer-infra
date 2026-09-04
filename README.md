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
docs/                  브랜치 간 계약 문서 (설계 결정 · 변수/출력 이름)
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
  45-karpenter/        Karpenter 컨트롤러/노드 IAM · 인터럽션 큐 (count 로 게이팅)
  47-argocd/           관리형 Argo CD 용 Capability Role · GitHub CodeConnections · access entry 정책
  50-app/              Terraform 자원 없음 (gitops 레포 담당)
eksctl/
  cluster-prod.yaml    prod 클러스터. Terraform 이 만든 기존 서브넷을 받는다
  argocd-capability.yaml  EKS Capability for Argo CD. 클러스터 생성 뒤 적용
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

**Terraform apply 가 세 번이다.** 클러스터가 없는 상태 → 있는 상태 → ALB 가
있는 상태, 이 세 지점을 순서대로 지난다. 한 번에 끝내려 하면 존재하지 않는
클러스터·ALB 를 참조하다 실패한다. (`bitcomputer-gitops` 쪽 단계는 그 레포
README 를 본다 - 여기서는 이 레포가 관여하는 지점만 번호를 그대로 쓴다.)

```
1  00-bootstrap apply                                 ECR 미러 저장소 · gitops OIDC 역할
2  (gitops) scripts/mirror-images.sh                  인터넷 있는 곳에서 이미지·차트를 ECR 로 미러
3  environments/prod apply                            10 · 15 · 20 · 30 · 40(Bastion) · 47(역할·connection)
                                                        enable_karpenter=false enable_cloudfront=false
4  eksctl create cluster -f eksctl/cluster-prod.yaml   서브넷 id 를 output 값으로 채운 뒤 (20분쯤)
                                                        privateCluster 모드: 생성 중엔 public 을 열었다 닫는다
5  environments/prod apply                            enable_karpenter=true enable_bastion_cluster_access=true
                                                        → 45 계층 + Bastion access entry
6  (gitops) envs/prod/values.yaml 에 output 값 반영     시크릿 emr-platform/prod/app 은 Secrets Manager 에 손으로
7  Argo CD capability                                 CodeConnections 콘솔 승인 → Identity Center 확인
                                                        → eksctl create capability -f eksctl/argocd-capability.yaml
                                                        → environments/prod apply enable_argocd_cluster_access=true
                                                        → (gitops) bootstrap/{cluster-in-cluster,appproject-default,root-app}.yaml
8  (gitops) chart-v0.1.0 태그 push                     Helm 차트를 ECR 에 업로드
9  ALB 생긴 뒤 environments/prod apply                  enable_cloudfront=true alb_arn=<Gateway 가 만든 ALB ARN>
```

**Argo CD 는 클러스터에 설치하지 않는다.** EKS Capability(AWS 관리형)다 — 클러스터
안에서는 NAT 없이 GitHub 에 닿을 수 없어서다. `modules/47-argocd/README.md`.

**9단계가 7~8단계(Gateway)에 의존한다.** CloudFront Origin 에 ALB 가 필요한데
그것은 Gateway API 컨트롤러가 클러스터 안에서 만든다.

3·5·9단계 각각에서 이 절차를 반복한다.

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
→ Karpenter NodePool 삭제 · NodeClaim 이 다 사라졌는지 확인 (노드가 남으면 EC2 인스턴스가 고아로 남는다)
→ eksctl delete cluster -f eksctl/cluster-prod.yaml
→ terraform destroy
```

**VPC 엔드포인트 비용.** Interface 14종 x 3 AZ x 약 $0.0135/h ≈ **월 $414**
(ap-northeast-2). NAT 게이트웨이 1대(≈ $32/월 + 데이터)보다 훨씬 비싸다.
2026-09-04 에 알고도 NAT 없는 쪽을 택했다 - 인터넷 라우트 0 이라는 보안성이
근거다. 줄이려면 엔드포인트를 1 AZ 에만 두거나(≈ $138) 쓰지 않는 서비스를
뺀다. 결정 기록 `Projects/EMR/decision.md`.

**클러스터 생성을 CI 에서.** `eksctl create cluster` 는 AWS API 와(생성 중 잠깐
열리는) public 엔드포인트만 쓰므로 GitHub Actions 러너에서 돌 수 있다.
`00-bootstrap` 의 terraform 역할에 eksctl 이 만드는 역할·OIDC 공급자 권한을
넣어 두었다. 다만 그 뒤의 `kubectl apply bootstrap/*` 은 private 엔드포인트라
러너에서 못 한다 - Bastion 에서 손으로 하거나, CI 가 `aws ssm send-command` 로
Bastion 에 시키는 방식이 남는다(이번 범위 밖).

ALB 가 살아 있는 채로 서브넷을 지우면 ENI 의존 때문에 **오래 매달린 뒤
실패한다.** Karpenter 가 띄운 노드도 마찬가지다 - eksctl 이 만든 노드그룹이
아니라서 `eksctl delete cluster` 가 회수하지 않는다.

---

## 자주 빠뜨리는 것

**서브넷 EKS 태그.** `eksctl` 에 기존 서브넷을 넘기면 **태그를 추가하지 않는다.**
없으면 LB 컨트롤러가 서브넷을 못 찾고, **클러스터를 다 만든 뒤 Gateway 가 안 뜨는
형태로** 드러난다. `cluster-prod.yaml` 은 (VPC 까지 eksctl 이 만들던 PoC 정의와 달리) 기존
서브넷을 받으므로 세 태그 모두 `10-network` 모듈이 미리 붙여 둬야 한다.

```
private app  kubernetes.io/role/internal-elb = 1
private app  kubernetes.io/cluster/<cluster_name> = shared   # eksctl 이 기존 서브넷임을 인식하는 조건
private app  karpenter.sh/discovery = <cluster_name>          # EC2NodeClass 의 subnetSelectorTerms 가 참조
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

---

## 2026-09-03 에 바뀐 것 (feat/prod-layers)

`docs/2026-09-03-prod-layers-design.md` 계약대로 prod 층을 완성했다.

```
수정   00-bootstrap            ECR 미러 저장소 추가 · gitops/app 용 GitHub Actions 역할 추가
수정   modules/10-network      cluster_name 변수, 서브넷 태그(kubernetes.io/cluster · karpenter.sh/discovery)
수정   modules/15-vpc-endpoints  logs · ec2messages 추가 (14종)
신설   modules/20-security     데이터/Bastion SG · RDS KMS · Bastion IAM · WAF · ACM
신설   modules/30-data         RDS · EFS · S3 x2 · ElastiCache · AmazonMQ · AWS Backup
신설   modules/40-platform     Bastion(SSM 전용) · CloudFront VPC Origin · WAF 연결 설명
신설   modules/45-karpenter    Karpenter 컨트롤러/노드 IAM · SQS 인터럽션 큐 (count 로 게이팅)
신설   modules/47-argocd       관리형 Argo CD: Capability Role · CodeConnections · access entry 정책 (09-04)
신설   eksctl/argocd-capability.yaml  Argo CD capability 정의 (09-04)
신설   eksctl/cluster-prod.yaml   기존 서브넷을 받는 prod 클러스터 정의. PoC 정의(cluster-poc.yaml)는 지웠다
수정   environments/prod       30-modules.tf 에 security·data·platform·karpenter 배선,
                                40-outputs.tf 신설, variables.tf 에 cluster_name·enable_karpenter·
                                enable_cloudfront·alb_arn·domain_name·enable_argocd_cluster_access 추가
수정   00-bootstrap/50-ecr.tf  argocd·redis·aws-cli 미러 제거 (관리형 Argo CD, 09-04). ECR 16개
신설   00-bootstrap/60-ecr-scanning.tf  Inspector 지속 스캔 (미러 낡음 감지, 09-04)
수정   00-bootstrap/40-github-actions-permissions.tf  인라인 정책·eksctl 역할·OIDC 공급자·PassRole(eks/capabilities) (09-04)
수정   eksctl/cluster-prod.yaml  privateCluster 모드 (생성 중 public 열었다 닫음), Container Insights 애드온 주석 (09-04)
신설   modules/40-platform/40-bastion-eks-access.tf  Bastion access entry (enable_bastion_cluster_access, 09-04)
수정   modules/15-vpc-endpoints · 45-karpenter  enable_cloudwatch_observability (monitoring 엔드포인트 · 노드 역할 정책, 09-04)
```

`environments/dev` 는 뼈대(providers·locals·variables)만 있고 모듈 배선이 없다.
dev 환경을 실제로 만들 때 prod 의 `30-modules.tf` `40-outputs.tf` 를 옮겨 배선한다.

**설계 문서와 다르게 구현한 것 하나.** `40-platform` 의 Bastion `user_data` 는
dnf·curl 로 도구를 설치하지 않는다 - Private App Subnet 에 NAT 가 없어 그
설치 자체가 조용히 실패하기 때문이다. SSM Agent 재확인만 하는 no-op 로 줄이고,
kubectl·helm·eksctl·git·jq 설치 절차는 `modules/40-platform/README.md` 의 수동
단계(S3 로 중계)로 옮겼다. 자세한 이유는 그 README 를 본다.
