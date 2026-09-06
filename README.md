# bitcomputer-infra

BitComputer EMR의 AWS 인프라를 관리하는 Terraform 저장소다.

- Terraform: AWS 기반 인프라와 서비스 리소스
- eksctl: EKS 클러스터·관리형 노드그룹 및 Argo CD Capability
- bitcomputer-gitops: Kubernetes 리소스와 애플리케이션 배포 설정

애플리케이션 소스 코드는 이 저장소에서 관리하지 않는다.

## 기본 구성

```text
프로젝트    emr-platform
환경        prod / dev
기본 리전   ap-northeast-2
AZ          ap-northeast-2a · ap-northeast-2b · ap-northeast-2c
prod VPC    10.0.0.0/16
Subnet      Private App 3개 · Private Data 3개
Public      Public Subnet 없음
NAT         없음
AWS 연결    S3 Gateway Endpoint · Interface Endpoint
```

CloudFront는 글로벌 서비스다.
CloudFront용 WAF는 `CLOUDFRONT` 스코프로 `us-east-1`에서 관리하며,
사용자 지정 도메인의 CloudFront Viewer용 ACM 인증서도 `us-east-1` 인증서를 사용한다.

이 문서의 실행 기준은 `environments/prod`다.
dev 환경은 별도의 구성과 검증이 필요하다.

## 주요 리소스

| 리소스 | 구성 |
|---|---|
| RDS MySQL | db.t3.medium · gp3 20GiB · Multi-AZ · 자동 백업 7일 |
| ElastiCache Redis | cache.t3.medium · Primary 1개와 Replica 2개 |
| Amazon MQ | RabbitMQ 4.2 · mq.m7g.medium · 3 AZ 클러스터 |
| EFS | Private Data Subnet의 Mount Target |
| S3 | 로그 버킷 · X-ray 데이터 버킷 |
| AWS Backup | 지정된 태그가 있는 EBS 볼륨 선택 |
| Bastion | Amazon Linux 2023 · t3.medium · 암호화된 gp3 20GiB |
| Karpenter 지원 | IAM · Instance Profile · Access Entry · SQS · EventBridge |
| Argo CD 지원 | Capability IAM Role · CodeConnections · 조건부 접근 정책 |
| CloudFront/WAF | Private ALB 준비 후 조건부 생성 |

Redis는 현재 앱 호환성에 맞춰 전송 암호화와 인증을 사용하지 않는다.
저장 데이터 암호화는 활성화하며, 접근은 전용 Security Group으로 제한한다.
운영 보안 요구사항에 따른 추가 검토가 필요하다.

## 저장소 구조

```text
00-bootstrap/          Terraform State 및 실행 권한 기반
environments/
  prod/                Production 루트 모듈
  dev/                 Development 환경 구성
modules/
  10-network/          VPC · Subnet · Route Table · IGW
  15-vpc-endpoints/    S3 Gateway · Interface Endpoint · Endpoint SG
  20-security/         Data/Bastion SG · Bastion IAM/EKS 접근 · RDS KMS · WAF · 조건부 ACM
  30-data/             RDS · EFS · S3 · ElastiCache · Amazon MQ · AWS Backup
  40-platform/         Bastion · CloudFront/VPC Origin · 선택적 ALB 접근 규칙
  45-karpenter/        Karpenter 지원 AWS 리소스
  47-argocd/           AWS 관리형 Argo CD 지원 AWS 리소스
  50-app/              애플리케이션 배포 역할 설명
eksctl/                EKS 및 Capability 관련 설정
```

숫자 접두사는 Terraform 실행 순서가 아니다.
Terraform은 리소스 참조를 기준으로 의존성을 계산한다.

prod는 하나의 루트 State를 사용한다.
모듈 번호는 State 경계가 아니라 코드 분류다.

실제 `terraform.tfvars`, Backend 설정, State, 저장된 plan에는 환경 정보나
민감한 값이 포함될 수 있으므로 Git에 추가하지 않는다.
prod의 `.terraform.lock.hcl`은 버전 관리한다.

## Terraform이 직접 만들지 않는 것

| 대상 | 관리 주체 |
|---|---|
| EKS 클러스터·관리형 노드그룹 | eksctl |
| Kubernetes 애드온·ServiceAccount·애플리케이션 | eksctl 또는 GitOps의 지정된 관리 주체 |
| ALB·Listener·Target Group | Kubernetes의 AWS Load Balancer Controller |
| PVC 기반 EBS 볼륨 | EBS CSI Driver |
| Karpenter Controller·NodePool·EC2NodeClass | 별도 Kubernetes 배포 단계 |
| Argo CD Capability | 별도 eksctl 실행 단계 |
| Argo CD Application·AppProject | GitOps |
| GitHub Connection 승인 | 운영자 |
| 인증서 DNS 검증 레코드 등록·사용자 지정 도메인 DNS 연결 | 별도 DNS 관리 절차 |

이 저장소는 `kubernetes`와 `helm` provider를 사용하지 않는다.
AWS 기반 구성과 Kubernetes 배포 단계의 수명주기를 분리한다.

## 단계별 활성화

EKS나 ALB가 아직 없는 초기 환경에서는 해당 리소스에 의존하는 기능을
비활성화한다.

| prod 입력 | 초기 값 | 활성화 조건 |
|---|---|---|
| enable_bastion_cluster_access | false | EKS 생성 후 Bastion 읽기 접근 구성 |
| enable_karpenter | false | EKS와 OIDC Provider 생성 후 |
| enable_argocd_cluster_access | false | Capability와 해당 Access Entry 준비 후 |
| enable_cloudfront | false | Private ALB 및 접근 조건 준비 후 |
| manage_alb_ingress | false | ALB 접근 규칙을 Terraform이 관리하기로 결정한 경우 |

이미 활성화해 적용한 값을 단순히 초기 값으로 되돌리면 관련 리소스의 삭제가
계획될 수 있다. 실제 환경의 값을 유지하고 변경 전 plan을 검토한다.

일반적인 구성 흐름은 다음과 같다.

```text
Terraform Backend 및 실행 권한 준비
→ Network · VPC Endpoint · Security · Bastion · Data
→ eksctl로 EKS와 OIDC Provider 생성
→ Bastion EKS 접근 및 Karpenter AWS 지원 리소스 활성화
→ Argo CD IAM · CodeConnections 준비
→ GitHub 연결 승인 및 Identity Center 준비
→ eksctl로 Argo CD Capability 생성
→ 필요한 클러스터 접근 정책 연결
→ GitOps 및 Kubernetes 컨트롤러 구성
→ 컨트롤러가 Private ALB 생성
→ CloudFront/VPC Origin 및 WAF 활성화
```

Argo CD 지원 모듈을 적용하는 것만으로 Argo CD Capability나 애플리케이션이
설치되는 것은 아니다.

Karpenter 지원 모듈을 적용하는 것만으로 Controller나 자동 확장 노드가
생성되는 것도 아니다.

## 실행 및 검증

저장소 루트에서 실행한다.

```bash
terraform fmt -check -recursive modules environments/prod
terraform -chdir=environments/prod init
terraform -chdir=environments/prod validate

terraform -chdir=environments/prod plan \
  -lock-timeout=5m \
  -out=/tmp/emr-prod-review.tfplan

terraform -chdir=environments/prod show \
  -no-color /tmp/emr-prod-review.tfplan
```

생성·수정·삭제·교체 대상이 의도한 범위인지 확인한 뒤 적용한다.

```bash
terraform -chdir=environments/prod apply \
  -lock-timeout=5m \
  /tmp/emr-prod-review.tfplan

terraform -chdir=environments/prod plan -lock-timeout=5m
```

적용 후 추가 변경이 없다면 `No changes`가 출력된다.
이는 현재 활성화된 Terraform 구성과 실제 리소스가 일치한다는 의미이며,
애플리케이션 동작이나 비활성화된 기능까지 검증했다는 뜻은 아니다.

## 출력값

`environments/prod/outputs.tf`에서 후속 구성에 필요한 값을 제공한다.

- VPC와 Subnet ID
- Bastion Instance ID·Private IP·Role ARN
- 데이터 서비스 주소와 Secrets Manager ARN
- Karpenter Role·Instance Profile·Queue
- Argo CD Role·Connection·Repository URL
- CloudFront와 WAF 식별자

```bash
terraform -chdir=environments/prod output
terraform -chdir=environments/prod output -raw bastion_instance_id
terraform -chdir=environments/prod output -json private_app_subnet_ids
```

비활성화된 리소스의 출력이 `null`이면 출력 목록에 나타나지 않을 수 있다.
비밀번호 원문은 루트 출력으로 제공하지 않는다.

## 네트워크 및 권한 주의사항

Private App Subnet에는 다음 탐색 태그를 사용한다.

```text
kubernetes.io/role/internal-elb = 1
karpenter.sh/discovery = <cluster_name>
```

Karpenter 모듈은 활성화 시 EKS Cluster Security Group에 Discovery Tag를 추가한다.

IGW는 VPC에 부착하지만 Private Route Table에 IGW를 향하는 인터넷 기본 경로는
만들지 않는다. NAT도 없으므로 일반 인터넷 접근을 제공하지 않는다.

Data Security Group은 Private App Subnet CIDR에서 서비스 포트로 들어오는
접근을 허용한다. EKS 생성 전에도 구성할 수 있도록 Cluster SG 참조와 분리한다.

Bastion의 EKS 접근은 EKS 생성 후 별도 플래그로 활성화한다.
IAM의 AWS API 권한과 Kubernetes API 접근 권한은 구분한다.

## 백업과 민감정보

AWS Backup은 현재 계정·리전의 EBS 중 지정된 태그가 있는 볼륨을 선택한다.

```text
Backup = true
```

GitOps의 StorageClass에서 해당 태그를 실제 볼륨에 부여해야 한다.
백업 계획 생성뿐 아니라 대상 선택, 백업 작업 성공 및 복원 가능 여부를
별도로 검증한다.

RDS 자동 백업과 Redis Snapshot은 각 서비스 설정으로 관리한다.

Amazon MQ 비밀번호는 생성 후 Secrets Manager에 저장하지만 Terraform State에도
포함된다. State 저장소와 실행 역할의 접근 권한을 제한한다.

## 삭제 시 주의

전체 삭제를 단순히 `terraform destroy` 한 번으로 처리하지 않는다.

- 데이터 보존, 최종 Snapshot 및 Backup 보관 요구사항을 먼저 확인한다.
- CloudFront와 VPC Origin의 의존성을 해소한 뒤 ALB를 정리한다.
- 컨트롤러가 소유한 ALB는 해당 Kubernetes 리소스와 관리 주체를 통해 정리한다.
- EKS를 조회하는 Terraform 기능은 클러스터가 존재할 때 정리 계획을 검토한다.
- Karpenter 노드와 Kubernetes가 만든 볼륨 등도 별도로 확인한다.
- 공유 VPC·Subnet·Endpoint는 이를 사용하는 리소스 정리 후 삭제한다.
- `prevent_destroy`나 서비스 삭제 보호를 일괄 해제하지 않는다.

구체적인 삭제 순서와 데이터 보존 조치는 실제 배포 상태를 기준으로 결정한다.