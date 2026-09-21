# GCP Pilot Light와 사설 GitOps

기준: 2026-09-21, 세 저장소의 `feat/gcp-pilot-light-gitops` 브랜치.
이 문서의 변경은 코드·로컬 검증 단계다. 실제 GitHub 연결 승인, cloud apply, OCI 게시, DB 승격, Route 53 변경은 이 작업에서 실행하지 않았다.

## 선택한 구조

```text
개발자 → GitHub EMR PR → 사람 병합
  → GCP DR artifacts 수동 실행 → API/웹 검사 → DR Compose 빌드·기동 → 스캔
  → GitHub OIDC → GCP WIF → Artifact Registry/emr-images

GitOps PR → 차트·미러·렌더 검사 → 사람 병합
  → GCP GitOps artifacts 수동 게시 → emr-charts / emr-mirror
  → 검증한 digest·설정을 envs/gcp-dr에 반영 → 사람 병합

GKE Argo CD → Private Google Access → Developer Connect Git proxy → GitHub GitOps
           → Private Google Access → Artifact Registry의 OCI Helm 차트
           → Helm 렌더 → GKE Kubernetes API → Deployment/Service/Gateway/HTTPRoute/PVC

GKE 노드 → Artifact Registry/emr-images, emr-mirror → 컨테이너 이미지 pull
ESO → GKE Workload Identity → Google 단기 OAuth 토큰 → Argo repository Secret 갱신
```

**이미지와 Helm 차트는 AWS에서도 둘 다 필요하다.** 현재 AWS는 ECR 차트 + Git values를 관리형 Argo CD가 읽는다. GCP에서도 같은 분리를 유지하고, Git을 읽는 통로와 Argo CD 운영 주체만 바꾼다.

| 구분 | AWS | GCP 변경 |
|---|---|---|
| Argo CD 운영 | EKS 관리형 capability | GKE 안의 Argo CD. 버전·업그레이드·장애는 팀이 관리 |
| GitHub 접근 | CodeConnections | Developer Connect Git proxy + GSA 읽기 권한 |
| OCI 차트 | ECR | Artifact Registry `emr-charts` |
| 앱/외부 이미지 | ECR 앱·미러 저장소 | `emr-images` / `emr-mirror` |
| 환경값 | `envs/prod/values.yaml` | `envs/gcp-dr/values.yaml` |
| 시작점 | AWS `bootstrap`, `argocd` | 별도 `gcp/bootstrap`, `gcp/argocd`; AWS root가 읽지 않음 |
| 배포 결정 | GitOps PR의 사람 병합 | 동일. DR 승격·DNS는 추가 수동 결정 |
| 사설 통신 | 서비스별 VPC Endpoint | PGA VIP + DNS `googleapis.com`, `pkg.dev`, `gcr.io`, `developerconnect.dev` |

Git proxy의 Google 관리 서비스가 GitHub와 통신한다. GKE 노드에 NAT나 일반 인터넷 허용 규칙을 추가하지 않는다. Developer Connect는 Argo CD 관리형 서비스가 아니며, Argo CD 자체를 대신 운영하지 않는다.

## Terraform과 저장소 경계

```text
bitcomputer-infra/
├─ 00-bootstrap/                 # 기존 AWS, 변경하지 않음
├─ environments/prod/            # 기존 AWS. 기존 VPN 작업 보존
├─ modules/                      # 기존 AWS. 기존 VPN 작업 보존
└─ gcp/
   ├─ 00-bootstrap/
   │  ├─ 20-services.tf          # Developer Connect / STS API 추가
   │  └─ 50-github-oidc.tf       # 두 repo별 WIF·게시 SA·AR writer
   ├─ modules/
   │  ├─ 10-network/            # Git proxy용 PGA 사설 DNS 추가
   │  ├─ 20-security/           # 기존 노드/Bastion/ESO/앱 권한 유지
   │  ├─ 25-vpn/                # 기존 AWS 연결 유지
   │  ├─ 30-sql/                # 비공개 Cloud SQL destination
   │  ├─ 35-dms/                # AWS RDS 초기 적재·CDC
   │  ├─ 40-platform/           # Bastion·LB 주소·인증서·Armor 유지
   │  ├─ 45-gitops/             # 신규 connection/link·Git reader GSA/WI·AR reader
   │  ├─ 50-app/                # 파일 버킷·시크릿 유지
   │  ├─ 65-redis/              # 활성화 데이터
   │  └─ 66-filestore/          # 활성화 데이터
   ├─ environments/dr/
   │  ├─ 26-gitops-variables.tf
   │  ├─ 30-pilot-network.tf ... 34-pilot-dms.tf
   │  ├─ 60-activation-data.tf ... 90-activation-app.tf
   │  └─ 95-outputs.tf
   ├─ gke/cluster-dr.yaml       # Terraform output과 결합할 클러스터 템플릿
   ├─ deployment/               # 설정·증거·릴리스 입력 예시, 차트는 GitOps로 이동
   └─ scripts/
      ├─ cluster.py             # Bastion의 GKE 생성/노드 증감
      ├─ git_connection.py      # proxy 활성화/실제 연결 확인
      ├─ gitops.py              # output → 비민감 GitOps 파일 / 활성화 values
      ├─ gitops_bootstrap.py    # ESO → Argo → 단기 인증 → root
      ├─ dr_readiness.py        # 수동 전환 증거 누락/최신성 검사
      └─ service.py             # 기존 Helm 호환 경로, Argo 소유 확인 시 차단

bitcomputer-gitops/
├─ charts/emr-gcp-dr/           # GCP 앱 차트의 유일한 원본, 0.3.0
├─ envs/gcp-dr/values.yaml
├─ gcp/bootstrap/              # project·Git/OCI 인증·root
├─ gcp/argocd/                 # 앱·ESO Applications
├─ platform/gcp/               # Argo/ESO values
├─ gcp/artifacts.json          # 외부 이미지 digest·차트 archive checksum
└─ .github/workflows/gcp-artifacts.yml

bitcomputer-emr/
├─ 기존 Redis AUTH/TLS/CA·DR 가드 변경 유지
├─ .github/gcp/                # DR CI 오버레이·게시 검사·테스트
└─ .github/workflows/gcp-artifacts.yml
```

AWS처럼 번호를 붙인 작은 모듈과 root 호출을 사용한다. 기존 GCS bootstrap/dr state 두 개를 유지한다. 노드 개수 때문에 새로운 Terraform state를 만들지 않는다. AWS S3 state와 GCP GCS state는 별개이며 GCP 배포에서 AWS state를 읽지 않는다. GKE는 기존 선택대로 Terraform 소유가 아니라 Bastion의 `cluster.py`/gcloud 소유다.

## 처음 한 번의 순서

1. **로컬 PC / Terraform**: `gcp/00-bootstrap`의 현재 backend·tfvars로 plan/apply한다. `github_ci_enabled=true`, GitHub 조직 숫자 ID 및 EMR/GitOps repository 숫자 ID를 지정하면 저장소별 게시 SA와 WIF가 생긴다. 기본값은 false다.
2. **로컬 PC / Terraform dr**: `gitops_enabled=true`, `gitops_repository_enabled=false`로 connection과 읽기 SA를 만든다. 기존 데이터·네트워크 입력값을 유지한다.
3. **Google 콘솔 / Developer Connect**: 해당 connection의 GitHub 설치·조직 승인을 완료하고 `bitcomputer-gitops` 한 저장소만 연결한다. 이 단계에는 GitHub 조직의 App 설치 권한이 필요하다. 개인 PAT를 Pod에 배포하지 않는다.
4. **로컬 PC / Terraform dr**: `gitops_repository_enabled=true`로 repository link를 생성한다. GKE가 이미 있다면 기존 `enable_workload_identity_bindings=true`도 적용한다. 없다면 먼저 기존 GKE 생성 절차를 수행한 뒤 다시 apply한다.
5. **로컬 PC**: `terraform output -json`을 보안된 작업 디렉터리에 저장한다. 전체 output/state를 Git에 넣지 않는다. proxy 확인:

   ```sh
   python gcp/scripts/git_connection.py --terraform-output outputs.json --enable --confirm-project PROJECT_ID
   python gcp/scripts/git_connection.py --terraform-output outputs.json
   ```

   google provider 7.46.1에는 `git_proxy_config`가 없다. connection/link/IAM/DNS는 Terraform이 관리하고 **proxy enabled 플래그만 이 스크립트로 관리**한다. provider가 감지하지 못하는 drift이므로 재구축·리허설 때 조회한다. 콘솔 설치 승인과 활성화가 끝나도 VPC 내부 Git fetch 성공까지 검증한 것은 아니다.
6. **GitHub 두 저장소**: Environment `gcp-dr`, 배포 브랜치 main만 허용, 필요하면 required reviewer를 둔다. `github_publish` output을 각각 아래 variables에 넣는다. 장기 JSON key/secret은 없다.

   | 변수 | 값 |
   |---|---|
   | GCP_WORKLOAD_IDENTITY_PROVIDER | 각 repo provider 전체 이름 |
   | GCP_PUBLISH_SERVICE_ACCOUNT | 각 repo 게시 SA email |
   | GCP_PROJECT_ID / GCP_REGION | 대상 project / region |
   | GCP_IMAGES_REPOSITORY | EMR의 `emr-images` |
   | GCP_CHARTS_REPOSITORY / GCP_MIRROR_REPOSITORY | GitOps의 `emr-charts`, `emr-mirror` |

   WIF는 숫자 owner/repo ID, main, `gcp-dr`, `gcp-artifacts.yml@refs/heads/main`을 모두 제한한다. EMR은 images만, GitOps는 charts/mirror만 쓰고 DB·GKE·DNS 권한은 없다. **브랜치 PoC를 위해 이 조건을 느슨하게 만들지 않는다.** 병합 전 실계정 PoC는 승인된 운영자의 단기 gcloud 인증으로 수동 게시한다.
7. **인터넷 있는 실행 환경 / GitHub Actions**: GitOps 플랫폼 산출물과 EMR 두 이미지를 먼저 게시한다. 결과 `published.json`의 실제 digest로 `release.json.example`을 채운다. ECR을 복사 원본으로 요구하지 않는다. EMR과 AWS가 같은 소스/Dockerfile을 사용하지만 별도 빌드 결과의 byte digest가 항상 같다는 보장은 없다.
8. **로컬 PC**: `release.json`의 실제 GKE 버전, 앱 revision, digest·차트 버전으로 bundle을 만든다.

   ```sh
   python gcp/scripts/gitops.py render --terraform-output outputs.json --release release.json --output-dir generated-gcp
   ```

   생성 파일은 비민감 설정이며 `.yaml` 안의 JSON은 유효한 YAML이다. GitOps의 같은 경로에 복사하고 diff를 검토한다. `appEnabled=false`를 유지한 상태로 GitOps에 반영한다. 현재 체크인된 `emr-dr-example`/반복 문자 digest는 테스트 예시이며 실제 배포값이 아니다. pre-merge PoC에서는 `--revision feat/gcp-pilot-light-gitops`처럼 실제 브랜치를 지정한다.
9. **Bastion**: GKE private credentials를 전용 kubeconfig로 가져온다. 동일 입력·bundle·스크립트·기존 도구를 GCS tools 버킷/IAP로 전달한다. Bastion에 GitHub 인터넷 접근이나 신규 다운로드를 허용하지 않는다.

   ```sh
   python gcp/scripts/gitops_bootstrap.py install --terraform-output outputs.json --release release.json --config cluster-dr.yaml --bundle-dir generated-gcp --kubeconfig dr.kubeconfig
   # 명령과 대상 검토 후 실행
   python gcp/scripts/gitops_bootstrap.py install --terraform-output outputs.json --release release.json --config cluster-dr.yaml --bundle-dir generated-gcp --kubeconfig dr.kubeconfig --execute --confirm-project PROJECT_ID --confirm-gitops-standby
   ```

   Bootstrap은 AR 로그인 → ESO → Argo CD → repository Secret 생성/만료 확인 → root 순서다. Git을 읽기 전에 인증을 만드는 순환 의존성을 이 초기 작업으로 푼다. root가 앱과 ESO를 관리하고 Argo CD 자체 업그레이드는 Bastion에서 별도 버전 검토 후 수행한다. ESO Application은 큰 CRD의 last-applied annotation 제한을 피하도록 `ServerSideApply=true`를 사용한다.

## 장기 토큰 없이 Git/차트 읽기

- ESO `GCRAccessToken` generator가 `argocd/gitops-reader` KSA로 Workload Identity를 사용한다. GSA에는 **프로젝트 범위**의 `roles/developerconnect.gitProxyReader`와 **charts 저장소 범위**의 Artifact Registry reader를 부여한다. Git proxy 역할은 읽기 전용이지만 특정 link만 허용하는 권한은 아니다.
- Developer Connect는 IAM의 `resource.name` 조건을 지원하지 않는다. 이 프로젝트에는 검토한 GitOps 연결 하나만 두는 운영 기준을 적용하고, 다른 repository link를 추가할 때 기존 reader의 읽기 범위 확대를 검토한다. 엄격한 저장소 격리가 필요하면 별도 Developer Connect 프로젝트와 프로젝트 간 WI 구성을 추가 설계해야 한다. GitHub App의 selected repository 설정과 Argo AppProject source 제한은 별도로 유지한다.
- generator의 `password`는 Google OAuth access token이다. `username/password/expiry`를 두 `ExternalSecret`의 Argo repository Secret으로 템플릿한다. Git username은 `unused`, OCI username은 `oauth2accesstoken`이다.
- 30분마다 재발급하며 만료 시각만 Secret annotation에 기록한다. 토큰·개인키를 Git values나 터미널 출력으로 내보내지 않는다. 1시간 이상 운용 후 실제 교체와 Git/OCI 재접근을 PoC에서 확인해야 한다.
- 이미지 pull은 노드 SA가 수행한다. Argo reader에 images writer 권한을 주지 않는다.

## Pilot Light와 재기동

상시 유지: VPC/PGA/DNS, VPN/Cloud Router, 복제 Cloud SQL, Redis, Filestore/파일 복사 대상, Secret Manager, Artifact Registry, GKE control plane, Developer Connect, GCS state/tools, 예약 LB IP·인증서·Cloud Armor. SQL/Redis/Filestore와 GKE control plane 비용은 노드가 0이어도 남는다.

GKE default-pool을 0으로 줄이면 **Argo CD·ESO·앱 Pod도 모두 중지**한다. 자체 Argo를 상시 실행하려고 별도 노드를 남기는 구성은 이번 선택에 포함하지 않는다. DB CDC는 관리형 DB/VPN에서 지속할 수 있다. 파일 복사 작업을 Pod에만 두면 함께 멈추므로 별도 실행 위치/스케줄이 필요하다. 이 변경에서 파일 연속 복제 서비스를 구현한 것은 아니다.

대기 전: GitOps `appEnabled=false` 반영 → Argo Synced 확인 → 앱 Deployment가 제거됐는지 확인 → 트래픽 없음 확인 → 기존 `cluster.py standby --confirm-no-production-traffic`로 CA를 끄고 노드 0. 데이터 PVC/PV는 `Prune=false,Delete=false`, PV는 Retain을 유지한다. 정상 서비스 중인 GCP를 다시 render한 false values로 덮지 않는다.

재기동: `cluster.py activate` → 노드 Ready/CSI 준비 → `gitops_bootstrap.py resume`로 저장소·브랜치를 대조하고 두 토큰 갱신 확인 → Argo Git/OCI 접근 확인 → DB 승격/단일 writer 확인 → `activation-values` 생성·GitOps 사람 병합 → 서비스 검증 → 수동 Route 53 변경. resume에도 install과 같은 입력과 `--revision`, `--confirm-gitops-standby`를 전달한다. 기존 bundle 경로를 다른 설정으로 덮어쓰지 않는다.

```sh
python gcp/scripts/gitops.py activation-values --terraform-output promoted-outputs.json --release release.json --output-dir activation-review --confirm-project PROJECT_ID --confirm-write-authority
```

이 명령은 실제 Cloud SQL이 RUNNABLE/독립 primary인지 조회한 뒤 **values 파일만 생성**한다. DB 승격, 자동 Git push/PR/merge, DNS 변경을 하지 않는다. GitOps PR이 거절되면 main과 실행 서비스는 바뀌지 않는다.

## 기존 Helm 배포를 인수할 때

차트 원본만 infra에서 GitOps로 옮겼으며 release `emr-dr`, namespace `bitcomputer`, Deployment/Service 이름과 PV/PVC 이름은 유지했다. AppProject가 다르고 Argo application 이름은 `gcp-dr-bitcomputer`다. Argo tracking을 annotation으로 설정해 기존 앱 selector를 바꾸지 않는다.

실행 중인 GCP 업무를 중지·이관하는 별도 창에서 live manifest와 새 Helm render를 비교한다. 데이터 리소스의 delete/recreate가 없어야 한다. 기존 Helm release가 있으면 초기 적용에 `--adopt-existing-helm` 확인을 요구한다. **`helm uninstall emr-dr`를 실행하지 않는다.** 이후 같은 앱/ESO를 Helm과 Argo 양쪽에서 변경하지 않는다. 앱 소유 ConfigMap이 있으면 `service.py --execute`는 거절한다.

REGIONAL Filestore 지원 버전 검사는 Helm template가 GKE build suffix를 잃는 문제를 피하기 위해 `filestore.gkeVersion`에 기록한 실제 버전을 사용한다. Bootstrap은 master와 node pool의 live 버전도 따로 검사한다. 이 값만 임의로 높여 호환성을 보장할 수 없다.

## Argo UI와 검증

Argo server는 ClusterIP이며 공용 Ingress/Gateway를 만들지 않는다. 승인된 운영자가 IAP SSH로 Bastion에 들어가 `kubectl --kubeconfig dr.kubeconfig -n argocd port-forward service/argocd-server 8443:443 --address=127.0.0.1`를 실행하고 로컬 SSH forwarding으로 연결한다. admin 초기 암호는 권한 있는 운영자가 Kubernetes Secret에서 확인하고 바꾼다. IAP 사용자가 곧 Argo RBAC 사용자가 되는 것은 아니다. 팀 공용 장기 운영 시 SSO/RBAC·백업/업그레이드 정책은 추가 운영 과제다.

완료 증거는 [failover/failback PoC](failover-failback-poc.md)의 순서로 수집한다. 로컬 mock/render 성공만으로 Git proxy 실접속, 토큰 교체, 실제 업무, RTO/RPO가 검증됐다고 표현하지 않는다.

공식 근거: [Developer Connect Git proxy](https://docs.cloud.google.com/developer-connect/docs/configure-git-proxy), [IAM resource 조건 지원 범위](https://docs.cloud.google.com/iam/docs/conditions-resource-attributes), [PGA 도메인](https://docs.cloud.google.com/vpc/docs/configure-private-google-access#domain-options), [ESO GCRAccessToken](https://external-secrets.io/latest/api/generator/gcr/), [Argo private repositories](https://argo-cd.readthedocs.io/en/stable/user-guide/private-repositories/), [Argo multi-source](https://argo-cd.readthedocs.io/en/stable/user-guide/multiple_sources/), [Argo server-side apply](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-options/#server-side-apply).
