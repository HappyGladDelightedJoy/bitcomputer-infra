# bitcomputer-infra

BitComputer EMR의 AWS 인프라 정의다. `feat/dev-layers`는 main의 보안·Karpenter, prod-layers의 운영 연결, data 브랜치의 데이터 운영 기능을 통합한 브랜치다.

**현재 변경과 적용 방법은 [data 통합·Terraform 보완](docs/2026-09-06-data-completion.md)을 참고한다.** [1차 브랜치 통합 기록](docs/2026-09-06-dev-layers-integration.md)은 data 이식 전의 이력이다. 브랜치 반영과 실제 AWS 배포는 별개다.

## 리소스 소유권

| 구성 | 생성·관리 주체 |
|---|---|
| VPC, Endpoint, SG/IAM/KMS, 데이터 서비스, Bastion, CloudFront | 이 저장소의 Terraform |
| EKS, system 관리형 노드그룹, 기본 서비스 IRSA, 애드온 | 이 저장소의 eksctl 정의 |
| 추가 S3 소비자 IRSA | modules/50-app. ServiceAccount/Pod 연결은 GitOps |
| Managed Argo CD capability | eksctl. Terraform은 역할·CodeConnections·접근 정책 담당 |
| Deployment, Service, Gateway, PVC, Karpenter NodePool | bitcomputer-gitops의 Argo CD/Helm |
| Internal ALB, listener, target group | GitOps Gateway를 처리하는 AWS Load Balancer Controller |
| ArangoDB용 EBS, EFS Access Point | 각각 CSI 드라이버가 StorageClass/PVC에 따라 생성 |

PV/PVC는 Kubernetes의 저장소 연결 계층이다. PVC를 사용해도 실제 저장 장치인 EBS/EFS는 필요하다. Terraform은 공유 EFS 파일시스템·mount target을 만들고, 개별 PVC와 PV는 GitOps/Kubernetes가 관리한다.

## 구조와 상태

```text
00-bootstrap/          로컬 state: S3 state bucket · OIDC · 실행 역할 · ECR
environments/prod/     아래 8개 모듈을 호출하는 운영 root
environments/dev/      독립 VPC/state와 8개 모듈을 연결한 dev root
modules/10-network     VPC · private app/data subnet 각 3개 · IGW · route table
modules/15-vpc-endpoints  S3 Gateway · Interface Endpoint
modules/20-security    서비스별 SG · Bastion IAM · RDS KMS · WAF/ACM
modules/30-data        RDS · EFS · S3 2개 · ElastiCache · Amazon MQ · Backup
modules/40-platform    Private Bastion · 도구 S3/SSM 설치 · EKS access · CloudFront/로그
modules/45-karpenter   controller/node IAM · instance profile · queue · discovery
modules/47-argocd      capability role · CodeConnections · EKS access policy
modules/50-app         선택 S3 소비자의 ServiceAccount별 IRSA
eksctl/               cluster-prod.yaml · argocd-capability.yaml
scripts/validate.py    AWS 없이 실행하는 정적 검증·모의 테스트
```

숫자 접두사는 모듈 정리용이며 실행 matrix가 아니다. Terraform은 root의 의존성 그래프에 따라 실행한다. prod state는 `prod/main/terraform.tfstate` 하나다. dev는 별도 `dev/main/terraform.tfstate`, bootstrap은 로컬 state를 사용한다.

prod/dev의 `00-backend.tf.example`을 bootstrap 이후 `00-backend.tf`로 복사해 계정 값을 채운다. 실제 backend 파일과 tfvars/state/plan은 커밋하지 않는다. 실제 AWS 배포 CI에서는 backend 파일과 S3 `use_lockfile`이 필요하다. PR validation은 backend 없이 실행한다.

## 네트워크

기본 리전은 ap-northeast-2, AZ는 a·b·c다. prod VPC 예제는 10.0.0.0/16이다. CloudFront용 WAF·ACM은 us-east-1 provider alias를 사용한다.

public subnet·NAT·private subnet의 인터넷 기본 경로는 만들지 않는다. IGW는 CloudFront VPC Origin 요건 때문에 VPC에 부착한다. Private 노드의 이미지 pull은 ECR API/DKR 및 S3 Endpoint를 사용한다. GitHub runner와 이미지 미러 실행기는 인터넷이 있는 외부 영역에서 실행한다.

## 최초 구축 순서

| 단계 | 작업 |
|---|---|
| 0 | AWS 로그인 및 대상 계정 확인 |
| 1 | 로컬에서 00-bootstrap apply, state 보관, 출력 역할 ARN을 GitHub variables에 등록 |
| 2 | 인터넷이 있는 실행기에서 GitOps mirror-images.sh로 필요한 이미지·chart를 ECR에 반입 |
| 3 | prod foundation apply: Karpenter/Bastion access/Argo CD access/CloudFront 모두 false |
| 4 | VPC·subnet output을 eksctl YAML에 반영하고 EKS·system nodes·IRSA·addons 생성 |
| 5 | prod cluster apply: Karpenter와 Bastion access를 true로 설정 |
| 6 | GitOps values에 runtime output 반영, 앱 secret 준비, 앱 이미지 8개와 앱 Helm chart 발행 |
| 7 | CodeConnections 승인·Identity Center 확인 후 managed Argo CD capability 생성 |
| 8 | prod delivery apply: 기존 true 값 유지, Argo CD access=true. private 경로에서 cluster 등록·bootstrap 후 sync |
| 9 | Gateway가 만든 Internal ALB 확인 후 prod edge apply: 기존 true 값 유지, CloudFront=true와 alb_arn 지정 |

단계 1 뒤 앱 테스트/build/ECR 발행과 infra foundation 작업은 병렬 진행할 수 있다. 이미지와 chart는 해당 Application의 첫 sync 전에 준비한다. EKS/capability/ALB 준비 시점이 다르므로 prod apply는 이 순서에서 4회다.

최초 구축이 끝나면 매번 클러스터를 다시 만들지 않는다. 일반 앱 변경은 image → GitOps → Argo CD로, 일반 인프라 변경은 기존 활성화 flag를 유지한 plan/apply로 진행한다. 환경당 하나의 실행과 하나의 state lock을 사용하고, 적용 단계마다 새 plan을 만들고 검토한 그 plan을 apply한다. 실행 중 apply를 자동 취소하거나 `-target`으로 모듈 순서를 강제하지 않는다.

`eksctl privateCluster`의 초기 생성은 인터넷이 있는 실행 영역에서 수행한다. 이후 Kubernetes API는 private이므로 bootstrap 명령은 Bastion/SSM 또는 내부 runner가 필요하다. Bastion user_data는 SSM Agent만 시작한다. 도구 번들을 업로드하고 `bastion_tools_bundle`의 key/SHA를 입력하면 SSM이 private S3 경로로 설치한다. manifest는 같은 번들에 반입할 수 있다. 자세한 절차는 data 통합 문서에 있다.

## 검증

Python 3.9+와 Terraform 1.16.x가 필요하다. AWS provider는 6.62.0, random은 3.9.0으로 잠겼으며 Linux/Windows amd64 체크섬을 확인했다.

```bash
python scripts/validate.py
```

PATH 대신 `TF_BINARY`에 Terraform 실행 파일 경로를 지정할 수도 있다. provider 다운로드에는 registry 접근이나 검증된 mirror가 필요하다. 스크립트는 fmt, 세 root의 backend 없는 init/validate, dev/prod의 provider 모의 plan 테스트를 실행한다. 실제 AWS 자원 생성과 account plan/apply는 수행하지 않는다.

`.github/workflows/infra.yml`은 main 대상 PR 및 main·feat/dev-layers push 검증을 실행한다. 기본 수동 실행도 검증만 수행한다. saved-plan 배포는 main 수동 실행, 명시적 operation과 `AWS_OPERATIONS_ENABLED=true`가 필요하며 [배포 운영 절차](docs/terraform-deployment.md)를 따른다. 로컬 검증 통과를 실제 AWS 운영 완료로 해석하지 않는다. 엔진 지원·권한·네트워크·데이터 적재·rollout·백업 복원은 실제 환경에서 확인해야 한다.

## 기존 환경 적용과 철거

main/prod-layers를 이미 apply했다면 통합 문서의 state 주소·SG·cluster_name 변경 내역을 먼저 확인한다. 실제 state를 보지 않고 자동 migration을 실행하지 않는다. 이미 존재하는 RDS/MQ 로그 그룹은 새 문서의 import 입력으로 인수한다.

철거는 VPC Origin이 ALB를 참조하는 상태에서 ALB를 먼저 삭제하지 않도록 순서를 잡는다. CloudFront distribution/VPC Origin을 먼저 해제하고, controller가 살아 있을 때 Gateway/ALB와 Karpenter NodeClaim을 정리한다. 클러스터에 의존하는 Terraform access/tag 자원도 클러스터 삭제 전에 정리한다. 데이터 보존·삭제 보호와 최종 snapshot 정책을 확인한 뒤 클러스터·기반 자원을 정리한다. 이 저장소의 검증 작업은 철거를 실행하지 않는다.
