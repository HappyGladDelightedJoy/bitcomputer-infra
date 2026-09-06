# feat/dev-layers 통합 결과와 앱·Terraform CI/CD 설계

> 이 문서는 1차 통합 시점의 기록이다. 이후 data 이식·dev 연결·권한/로그 보완은 [최신 통합 문서](2026-09-06-data-completion.md)를 따른다.

2026-09-06에 원격 브랜치와 커밋 관계를 확인하고 작성했다. 이 문서는 이 브랜치의 현재 통합 기준이다. 이전 날짜의 설계 문서는 당시 제안과 결정의 이력으로 읽는다.

**결론: 기존 어느 한 브랜치에도 최신 구현 전체가 모여 있지 않았다.** main의 최신 보안·Bastion·Karpenter와 prod-layers의 운영 모듈 연결을 이 브랜치에서 통합했다. 별도 data 브랜치는 비교 후 완성된 prod 구현을 채택했다. Terraform 정적 검증과 provider 모의 테스트까지 확인했으며, AWS에 실제 배포한 상태를 뜻하지 않는다.

`feat/dev-layers`는 요청받은 **통합 브랜치 이름**이다. prod 리소스를 dev로 바꾸거나 dev 환경을 새로 배포한다는 뜻이 아니다.

## 1. 어떤 브랜치에 코드가 있었나

| 조사한 원격 브랜치 | 확인한 SHA | main 포함 여부 / 판단 |
|---|---|---|
| main | `bba75e433ae2a28bc5f737bedc86a1b675abbcef` | 통합 시작점. Karpenter 최신 변경 포함, prod 전체 연결은 없음 |
| feat/terraform-karpenter | `475b2a155eebe001c5565f1fa42ac8f6c8dbd1a7` | main의 조상. main과 파일 내용 동일 |
| feat/terraform-platform-bastion | `8d611d8813290816eb998dbb0f6edee14da9a8cd` | main에 포함 |
| feat/terraform-security | `63a0208ee7a417007be3752de914e43f161a9fe5` | main에 포함 |
| feat/terraform-network | `4df1e5a68c98c1c901c6b38e2e87ee495d820196` | main에 포함 |
| feat/terraform-bootstrap | `106dfe8f8f308fcd1402d5211b778938da33031c` | main에 포함 |
| fix-az-pinning | `456ccc366b32a7a51507bc790b2b004c4bf06a27` | main에 포함 |
| feat/prod-layers | `e814cda826624b0615edbd1864a97e83288f688e` | main과 분기. data·CloudFront·관리형 Argo CD·운영 연결 추가 |
| feature/terraform-data | `98cd1192a53d84f2f40268568a28794f1a9b75e6` | main과 분기. 데이터 계층의 별도 미완성 구현 |

main과 prod-layers의 공통 조상은 `051d4100d69d2fdda228599fec84997868b381ca`다. 조사 시 main만의 커밋 10개, prod-layers만의 커밋 11개가 있었다. main과 data의 공통 조상은 `73e22c69372fa42f7a939c3840db577ed08e8b7b`이며, 각각 17개·5개의 고유 커밋이 있었다. 따라서 커밋 날짜 하나로 브랜치 전체를 선택하면 다른 기능을 잃는다.

관련 저장소의 CI/CD 대조 기준은 앱 `feat/certificate-async-job` / `feat/cicd-pipeline`의 `0616e61dbaaf134de4ed34cfb0a01119c2e56ec7`, GitOps `feat/helm-chart`의 `d888670f1ae1c24e17529af327da2e9efaf75f1e`다. 이번 변경 대상은 infra의 새 브랜치뿐이다.

## 2. 통합한 내용과 충돌 해결 기준

| 영역 | 채택한 구현과 이유 |
|---|---|
| Network | main의 `eks_cluster_name` 입력 검증과 discovery 태그 유지. prod의 Kubernetes cluster 태그 추가. prod root의 `cluster_name`을 모듈 입력에 연결 |
| Endpoint | prod의 logs·ec2messages 추가와 선택적 monitoring endpoint 반영. NAT·인터넷 기본 경로는 생성하지 않음 |
| Security | main의 RDS·Redis·MQ·EFS 각각의 SG, 제한된 Bastion egress/IAM, RDS KMS 리소스 주소 유지. prod의 WAF·선택적 ACM 추가 |
| Data | prod의 RDS·EFS·S3·Redis·Amazon MQ·Backup 구현 채택. 공용 SG 입력을 서비스별 SG 4개로 바꾸어 main의 보안 정책과 연결 |
| Bastion / CloudFront | main의 SSM 전용 Bastion 정의 유지. prod의 EKS access entry·CloudFront VPC Origin 추가 |
| Karpenter | main의 분리된 node lifecycle/service IAM 정책과 클러스터 SG discovery 태그 유지. prod의 선택적 CloudWatch 노드 정책 추가 |
| Managed Argo CD | prod의 capability IAM role, CodeConnections, capability 생성 후 access policy association 반영 |
| Bootstrap / eksctl / prod root | prod의 ECR 16개, 앱·GitOps OIDC 역할, Inspector 스캔 설정, 운영 EKS/capability YAML, 7개 모듈 호출과 GitOps용 출력 반영 |

보안 모듈은 파일명이 다르더라도 동일한 SG/IAM/KMS를 선언하는 부분이 있었고, Karpenter는 같은 파일에 서로 다른 정책 구현이 있었다. 단순 파일 합치기나 한쪽 전체 덮어쓰기로 해결하지 않았다.

### 별도 data 브랜치에서 그대로 가져오지 않은 내용

| 비교 항목 | 확인 결과와 처리 |
|---|---|
| 공통 입력 | `name_prefix`, `common_tags` 등 중복 선언. 원본 모듈 `terraform validate`가 중복 변수 오류 6개로 실패. prod의 일관된 입력 구조 채택 |
| RDS / KMS | data 안에 별도 KMS 생성, 로그 그룹·보존 기간·파라미터 입력 확장. KMS는 main의 security 모듈이 소유하도록 유지. RDS 사이징·로그·백업 기본값은 더 나중의 prod 구현을 기준으로 함 |
| EFS | CIDR을 `subnet_id`로 전달, 미선언 `var.data_sg.id` 참조, `Elastic` 표기 등 오류. prod의 암호화·elastic 처리량·실제 Subnet ID 연결 채택. 접근 시 Standard 복귀 정책은 대안으로 남김 |
| S3 | data는 로그 버전 관리·365일 보존·계층 전환, X-ray IA 전환 등을 제안. prod는 로그 90일 만료, X-ray 비현재 버전 30일 만료. 서로 다른 보존 정책이므로 합산하지 않고 prod 정책 유지 |
| Redis | 리소스 이름은 `main`인데 출력은 `redis`를 참조하고 SG 참조도 불일치. IAM 인증이라는 주석과 실제 설정이 일치하지 않음. prod의 현재 앱과 맞는 6379/TLS 비활성 설정 유지 |
| Amazon MQ | 비밀번호 생성·Secrets Manager 저장은 prod에도 있음. 별도 data 출력의 `rabbit`/`mq_master` 참조는 실제 선언과 불일치. prod 리소스·출력 채택 |
| Backup / 03-data | 추가 보존·시간 입력과 복원 정책 주석은 별도 대안. `03-data`는 운영 리소스를 연결한 완성된 root가 아니므로 새 state 실행 단위로 가져오지 않음 |

이 대안들은 기존 data 브랜치에 남는다. 로그 보존·인증·복원 정책을 변경할 때 목적과 앱 영향을 결정한 뒤 별도 변경으로 반영해야 한다. 이 통합은 해당 브랜치를 통째로 merge했다고 주장하지 않는다.

### 통합 중 수정하고 재현 테스트를 추가한 결함

1. **최초 EFS plan 실패:** 새 Subnet ID를 `for_each` 집합의 키로 사용해 첫 apply 전에는 개수를 확정하지 못했다. 고정된 AZ 순서의 목록 인덱스를 키로 사용하도록 수정했다. VPC부터 생성하는 provider 모의 plan으로 실패·수정 후 통과를 확인했다.
2. **Bastion IP 출력 오류:** `bastion_private_ip`가 EC2 ID를 반환했다. 실제 `private_ip` 속성으로 수정하고 회귀 테스트를 추가했다.
3. **CloudFront 캐시 정책 ID 오류:** 존재하는 AWS Managed-CachingDisabled의 공식 ID로 수정했다. 환자 요청 경로에 이 정책이 지정되는지 검증한다. [AWS 공식 정책 목록](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/using-managed-cache-policies.html)
4. **Windows provider 검증 오류:** 잠금 버전은 그대로 유지하고 공식 서명으로 확인한 Windows 체크섬을 추가했다. Linux amd64·Windows amd64 모두 `terraform providers lock`으로 확인했다.
5. **Bastion → private EKS API ingress 누락:** access entry만으로는 TCP 연결이 허용되지 않는다. EKS 생성 후 Bastion SG에서 cluster SG로 TCP/443만 허용하는 규칙을 추가하고 flag·SG 방향·포트를 테스트했다. [AWS의 private API 접근 조건](https://docs.aws.amazon.com/eks/latest/userguide/cluster-endpoint.html#private-access)

## 3. Terraform은 어디까지 준비됐나

| 영역 | 새 브랜치 코드 상태 | 실제 운영에 남은 단계 |
|---|---|---|
| 00-bootstrap | S3 state 저장소·OIDC·역할·ECR·스캔 정의 연결, validate 통과 | 최초 로컬 apply, state 보관, GitHub 변수 등록, 실제 trust/권한 점검 |
| 10 / 15 / 20 | Network·Endpoint·SG/IAM/KMS·WAF/ACM을 prod root에 연결 | AWS 계정·리전에서 실제 plan/apply, 도메인 사용 시 ACM DNS 검증 |
| 30-data | RDS·EFS·S3 2개·ElastiCache·Amazon MQ·Backup 연결 | 엔진/인스턴스 지원 여부, quotas, DB/큐 접속·백업/복원, 데이터 적재 검증 |
| 40-platform | Private Bastion, 조건부 EKS 권한 및 CloudFront 연결 | Bastion 도구 반입과 필요한 S3 권한, ALB 준비 후 edge 적용 |
| 45-karpenter | EKS 이후 IAM/profile/queue/discovery 태그 생성 | GitOps controller/NodePool 배포, 실제 노드 생성·image pull 검증 |
| 47-argocd | capability 주변 AWS 자원과 권한 연결 | CodeConnections 승인, Identity Center, capability 생성/활성화, cluster 등록 |
| EKS / capability | `eksctl` YAML 존재 | `REPLACE` 값 반영 및 실제 실행. Terraform이 클러스터를 생성하는 구조는 아님 |
| 50-app | Terraform 리소스 없음 | Helm·Application·Service·Gateway·PVC는 GitOps가 소유 |
| environments/dev | provider·변수·locals 골격. validate만 가능 | dev 모듈 호출·출력·환경값 연결은 미구현 |
| Infra CI/CD | 이 브랜치에 로컬/CI 공용 검증 스크립트와 테스트 추가 | `.github/workflows` 기반 Terraform plan/apply·eksctl·SSM orchestration은 아직 미구현 |

**backend가 없는 설계는 아니다.** prod/dev 각각 `00-backend.tf.example`이 있으며, bootstrap 이후 계정 값을 채운 `00-backend.tf`로 복사하는 방식이다. 실제 파일은 gitignore 대상이므로 CI에서 준비해야 한다. prod state는 `prod/main/terraform.tfstate` 하나이며 모듈별 state가 아니다. bootstrap은 별도 로컬 state다.

## 4. 앱 CI와 Terraform CI의 의존 관계

CI는 코드 검증이고, 인프라 apply·GitOps 반영·클러스터 rollout은 배포 단계다. 검증 전체를 서로 기다리게 할 필요는 없다.

| 작업 | 서로 독립인 부분 | 선행 조건이 필요한 부분 |
|---|---|---|
| 앱 테스트 / 이미지 build·scan | 소스와 테스트용 의존 서비스로 실행. 운영 EKS·DB·CloudFront 불필요 | private base image를 쓰게 된다면 해당 registry 인증 필요. 현재 외부 runner가 빌드 |
| Terraform fmt / validate / mock test | 앱 이미지·EKS·운영 DB 없이 실행 | Terraform/provider 도구 설치 필요. `init -backend=false`로 실제 state는 사용하지 않음 |
| 실제 Terraform plan / apply | 앱 CI가 매번 성공할 때까지 기다릴 이유 없음 | bootstrap state/OIDC, 대상 환경 상태·권한. EKS/ALB 의존 자원은 해당 단계 이후 |
| 앱 이미지 ECR push | VPC·EKS·데이터 자원 완성 전에도 가능 | bootstrap의 ECR 저장소·앱 OIDC 역할 필요 |
| Helm chart publish / 외부 이미지 mirror | 앱 소스 테스트와 별개로 실행 가능 | bootstrap ECR 및 각 저장소에 쓰기 권한 필요 |
| 앱 CD / GitOps sync | 일반 앱 변경마다 Terraform 재실행 불필요 | 사용 이미지·차트 발행, EKS, 컨트롤러, runtime endpoint/secret/storage 계약 준비 |
| CloudFront 적용 | 앱 테스트나 이미지 빌드의 선행 조건이 아님 | GitOps Gateway가 만든 ALB가 실제 존재해야 함 |
| DB/Secret/IAM/스토리지 계약 변경 | 한쪽 변경만으로 끝나지 않을 수 있음 | infra 출력 + GitOps 설정 + 앱 호환성/마이그레이션을 함께 검증 |

예를 들어 화면 문구 변경은 앱 경로만, Backup 보존 기간 변경은 infra 경로만 실행한다. Redis TLS 전환은 Redis 설정·클라이언트 TLS·GitOps 환경값이 함께 바뀌므로 조정된 배포가 필요하다.

## 5. 최초 구축 순서에 맞춘 파이프라인

```mermaid
flowchart TB
  B[최초 bootstrap: state · OIDC · ECR] --> F[Infra foundation: network · security · data · Bastion]
  B --> A[App: test · build · scan · ECR push]
  B --> M[외부 이미지/컨트롤러 chart mirror]
  B --> H[GitOps 앱 Helm chart publish]
  F --> E[eksctl: EKS · system nodes · IRSA · addons]
  M --> E
  E --> K[Infra cluster: Karpenter IAM · Bastion access]
  K --> V[Infra outputs를 GitOps values에 반영]
  V --> C[CodeConnections 승인 · managed Argo CD capability]
  C --> D[Infra delivery: Argo CD access policy · cluster 등록]
  A --> S[Argo CD bootstrap / workload sync]
  M --> S
  H --> S
  D --> S
  S --> G[Gateway controller가 Internal ALB 생성]
  G --> X[Infra edge: CloudFront VPC Origin · distribution]
```

**초기 사용자 순서에서 바꿀 점:** 앱의 최초 이미지 발행 단계가 추가로 필요하다. 또한 `chart-v0.1.0` 발행을 root Application의 실제 sync보다 앞에 둔다. bootstrap을 먼저 해도 나중에 재동기화될 수 있지만, 처음부터 존재하는 차트·이미지를 참조하도록 순서를 잡는다.

Terraform root의 조건은 다음 네 단계다. 단계마다 전체 root를 다시 plan/apply한다. bootstrap apply는 이 표 밖이다.

| phase | Karpenter | Bastion access | Argo CD access | CloudFront | 진입 조건 |
|---|---|---|---|---|---|
| foundation | false | false | false | false | bootstrap 완료 |
| cluster | true | true | false | false | EKS ACTIVE, OIDC·system nodes 준비 |
| delivery | true | true | true | false | capability ACTIVE, 대상 access entry 존재, CodeConnections AVAILABLE |
| edge / 정상 운영 | true | true | true | true | ALB ARN 확인. 도메인 사용 시 인증서 검증 완료 |

따라서 capability 정책을 별도로 연결하는 현재 절차에는 **prod apply가 보통 4회** 필요하다. 3회라고 고정할 수 없다. 전제 자원이 모두 준비돼 있으면 일부 단계를 묶을 수 있지만, EKS/capability/ALB의 실제 준비 조건은 생략할 수 없다.

정상 운영에서 새 apply를 실행할 때 이미 활성화한 flag를 false로 되돌리면 해당 자원이 삭제 대상이 된다. 단계별 환경 설정을 명시적으로 저장하고 후속 단계는 앞 단계의 true 값을 유지한다. 예전 계획 파일을 다음 단계에서 재사용하지 않는다.

### Infra 파이프라인 권장 구성

1. **PR 검증:** fmt → backend 없는 init → validate → provider mock test. 이 브랜치의 `python scripts/validate.py`가 이 경로다. 실제 state 접근이 필요한 계획은 별도 신뢰된 실행 경로로 분리한다.
2. **배포 preflight:** 대상 commit·환경·phase 확정, state backend 준비, AWS OIDC 인증, 현재 단계의 외부 자원 확인. 존재하는 EKS를 무조건 `create cluster`로 다시 만들지 않고 구성 차이와 업데이트 경로를 확인한다.
3. **plan / 검토 / apply:** 같은 환경 설정과 같은 SHA로 저장한 plan을 검토하고 그 파일을 apply한다. 실제 운영 배포 승인 정책은 GitHub Environment 등으로 연결한다. plan에는 민감 데이터가 들어갈 수 있으므로 접근과 보관 기간을 제한한다.
4. **환경별 직렬화:** 동일 prod state에 대해 하나의 concurrency group과 S3 lock을 사용한다. 실행 중 apply를 자동 취소하지 않는다. 모듈 번호별 plan/apply matrix나 반복 `-target`은 쓰지 않는다.
5. **외부 단계 연결:** foundation 뒤 eksctl, cluster 뒤 output 전달, capability 뒤 delivery, ALB 뒤 edge를 실행한다. private Kubernetes API에 대한 `kubectl`은 SSM/Bastion 또는 VPC 내부 runner에서 수행한다. 인터넷이 있는 hosted runner가 private API에 직접 닿는 것으로 가정하지 않는다.

bootstrap의 Terraform 역할은 현재 infra main에 대한 OIDC trust다. 새 브랜치에서 AWS apply하도록 trust를 넓히지는 않았다. `environment: prod`를 추가하면 GitHub OIDC subject 형식도 달라지므로 workflow와 trust policy를 함께 맞춰야 한다. 앱 push 역할, chart push 역할, infra 배포 역할은 분리한다. [GitHub AWS OIDC 문서](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws)

### App 파이프라인 권장 구성

1. PR/feature에서 테스트와 push 없는 build·scan을 실행한다.
2. release 검증 완료 후 ECR에 push하고 repository·commit·tag·digest를 산출물로 남긴다. 첫 환경 구축에서는 필요한 이미지 8개를 모두 준비하고, 이후에는 변경된 이미지만 발행한다.
3. 모든 release 조건이 성공한 뒤 GitOps values 변경 PR을 생성한다. ECR에 존재하는 immutable 이미지와 대응하는 chart revision을 참조한다. chart가 digest 참조를 지원하면 digest로 고정한다.
4. GitOps 반영 후 managed Argo CD가 sync한다. 완료 조건은 지정 GitOps revision, 정상 health, 기대한 image digest, 핵심 API/비동기 작업의 smoke test다.
5. 앱 rollback은 이전 GitOps revision/이미지로 수행한다. DB schema 변경은 별도 호환성/복구 계획이 필요하며 Terraform 전체를 같이 되돌리지 않는다.

현재 앱 `ci.yml`은 ECR build/push 경로가 있으나, `build-push`는 push 이벤트에만 실행된다. PR·workflow_dispatch의 이미지 시험 경로가 없고, push job의 needs에 e2e가 없으며, AWS role 변수 미설정 시 push를 건너뛸 수 있다. GitOps values 승격 job도 없다. **CI gate 통과·이미지 발행·운영 배포 완료를 각각 구분해야 한다.** 이 문서는 설계이며 앱 workflow 자체는 이번 통합에서 수정하지 않았다.

두 저장소 사이에는 job `needs`를 직접 걸 수 없다. 초기에는 phase별 수동 실행과 실제 readiness 검사로 시작하고, 안정화 후 GitHub App 등 제한된 자격으로 `repository_dispatch`를 연결한다. 수신 workflow는 기본 브랜치에 있어야 하며, 이벤트를 받았다는 이유만으로 배포하지 않고 payload의 환경·source SHA·digest·GitOps revision과 실제 AWS 상태를 검증한다. [GitHub repository_dispatch](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#repository_dispatch)

GitOps chart 검증/발행은 보조 workflow로 남는다. 앱·infra라는 책임 경계가 YAML 파일을 정확히 두 개만 사용한다는 뜻은 아니다. GCP Artifact Registry 발행은 AWS 경로 완성 후 추가하며 현재 AWS 배포 성공 조건에 포함하지 않는다.

## 6. NAT 없이 어떻게 연결되는가

| 주체 | 연결 경로 |
|---|---|
| 인터넷이 있는 GitHub runner / 미러 실행기 | GitHub·외부 registry → build/mirror → AWS 공개 API·ECR. VPC의 NAT가 필요하지 않음 |
| Private EKS 노드 | ECR API/DKR Interface Endpoint와 S3 Gateway Endpoint로 컨테이너 이미지 수신 |
| Private Pod / 컨트롤러 | 역할 권한 + 각 AWS 서비스 Endpoint. DB·Redis·MQ·EFS는 같은 VPC의 사설 주소/SG로 접근 |
| Managed Argo CD | AWS가 운영하는 실행 영역에서 CodeConnections·ECR 소스를 읽고 대상 EKS에 접근. 사용자 VPC 안에 GitHub 인터넷 egress가 필요한 Argo CD Pod를 설치하는 구조가 아님 |
| 운영 bootstrap 명령 | runner → SSM API → Bastion SSM Agent → private Kubernetes API. 도구·manifest를 전달할 경로와 IAM 권한은 별도 준비 |
| 외부 사용자 | CloudFront → VPC Origin → Internal ALB → EKS 서비스. IGW 부착은 VPC Origin 요건이며 private subnet에 인터넷 기본 경로를 만들지 않음 |

즉 **시스템 전체가 인터넷을 전혀 쓰지 않는 것은 아니다.** 빌드·외부 이미지 수급은 인터넷이 있는 영역에서 수행하고, 서비스 실행 VPC는 NAT 없이 동작하도록 분리한다. public registry pull-through cache의 최초 fetch를 private node가 대신 수행할 것이라고 가정하지 말고, 필요한 이미지·chart·모델·도구를 사전에 반입한다. [ECR VPC Endpoint](https://docs.aws.amazon.com/AmazonECR/latest/userguide/vpc-endpoints.html), [EKS CodeConnections](https://docs.aws.amazon.com/eks/latest/userguide/integration-codeconnections.html)

관리형 Argo CD는 CD 컨트롤러의 운영을 AWS에 맡긴다. 이미지/차트 버전 선택, sync 정책, EKS 권한, secret·storage 계약, rollout 검증과 rollback 설계는 계속 프로젝트 책임이다. [관리형 Argo CD 클러스터 등록](https://docs.aws.amazon.com/eks/latest/userguide/argocd-register-clusters.html)

## 7. 기존 환경에 적용하기 전에 확인할 차이

- **main을 이미 apply한 환경:** root 입력 `eks_cluster_name`은 통합 prod에서 `cluster_name`으로 연결된다. main 기본 이름은 `emr-platform-prod-eks`, prod 설정은 `emr-platform-prod`였다. 현재 존재하는 EKS 이름, eksctl YAML, GitOps 값에 맞춰 입력을 결정해야 한다. 이름을 바꾸는 것과 기존 클러스터를 이전하는 것은 다르다.
- **prod-layers를 이미 apply한 환경:** 공용 data SG에서 서비스별 SG로 전환되고 Bastion/KMS/IAM의 일부 Terraform 주소·속성이 main 기준으로 달라진다. 기존 state를 확인해 주소 매핑/import와 SG 교체 계획을 검토해야 한다. 임의의 `moved` 블록으로 하나의 SG를 네 개로 이전할 수는 없다.
- **기존 EFS mount target:** 주소 키가 Subnet ID에서 `"0"`, `"1"`, `"2"`로 바뀐다. 실제 적용된 state가 있으면 AZ 순서별 기존 ID를 확인하고 주소를 이동해 불필요한 재생성을 피한다. 이번에는 state 이동을 실행하지 않았다.
- `eksctl`의 계정·리전·서브넷 자리표시자와 service account/IRSA·애드온 호환성을 확인해야 한다. 기존 IRSA ServiceAccount가 Helm에서 덮어써지지 않아야 한다.
- S3 버킷 생성만으로 로그 delivery, 모델 업로드, seed Job 접근 권한이 완성되는 것은 아니다. producer·consumer별 IAM/버킷 정책과 실제 업로드/조회 경로를 검증해야 한다.
- 실제 CodeConnections 승인·Identity Center·capability, Secrets Manager 값, Bastion 도구 bundle/전송 권한, ECR 자산 존재와 새 private 노드의 pull은 별도 준비·검증 항목이다.

## 8. 이번 검증 범위

Terraform 1.16.0 / AWS provider 6.62.0 / random provider 3.9.0 기준이다.

```bash
python scripts/validate.py
```

이 스크립트는 fmt 검사, bootstrap/dev/prod 세 root의 backend 없는 init과 validate, prod 테스트 묶음을 실행한다. 테스트는 provider를 모의 처리한 plan이며 AWS 자원 생성·실제 account plan·apply·state migration·EKS 생성은 실행하지 않는다. 현재 13개 테스트가 단계별 gating, root 연결, 서비스별 SG, EFS 최초 plan, Bastion 출력, CloudFront 정책을 확인한다.

validate/test 통과는 Terraform 참조와 계획 로직의 검증이다. 실제 IAM 허용 여부, 서비스 quotas/지원 버전, 네트워크 도달성, 데이터 마이그레이션과 운영 복원 성공까지 보장하지 않는다. [Terraform validate 범위](https://developer.hashicorp.com/terraform/cli/commands/validate), [provider mocking](https://developer.hashicorp.com/terraform/language/tests/mocking)
