# GCP Pilot Light GitOps 설계

사용자가 선택한 구성: GKE의 자체 운영 Argo CD, GitHub GitOps 저장소,
Developer Connect Git proxy, Artifact Registry. AWS 장애 시 Route 53만 사용할 수
있으며 DR 결정과 DB 승격, 트래픽 전환, 복귀는 사람이 수행한다.

## 책임과 배치

- infra: 로컬 Terraform으로 GCP 기반을 관리하고 GCS의 기존 bootstrap/dr state를 유지한다.
  GKE는 기존처럼 Bastion의 gcloud 스크립트가 관리한다.
- gitops: GCP 앱 차트의 원본, 환경 values, Argo Application, 플랫폼 설정을 관리한다.
  AWS의 ECR chart + Git values와 같이 GCP는 AR chart + Git proxy values를 사용한다.
- emr: 동일한 DR 호환 frontend/API를 GCP에서도 빌드·검사·게시한다. AWS ECR 복사를
  재해 시 필수 단계로 두지 않는다. 배포 승인은 GitOps PR의 사람이 수행한다.
- GCP 차트는 `charts/emr-gcp-dr`로 이전한다. AWS 차트와 리소스 주소는 변경하지 않는다.
  기존 GCP Helm release `emr-dr`, namespace `bitcomputer`, PV/PVC 이름은 보존한다.
- GKE 노드 0개 대기에서는 Argo CD와 ESO도 실행되지 않는다. 재기동 후 ESO가 먼저
  Google 단기 토큰을 발급하고 Argo CD가 Git/OCI를 읽을 수 있어야 한다.

## 인증과 사설 연결

Private Google Access DNS에 `developerconnect.dev`를 추가한다. 일반 인터넷
default route/NAT/외부 IP는 추가하지 않는다. Developer Connect가 GitHub와 통신한다.
GitHub 설치 승인은 사람이 처리한다. Git proxy Reader만 부여하고 쓰기 권한은 부여하지 않는다.

Google Terraform provider 7.46.1에는 git_proxy_config가 없다. 연결과 저장소 링크, IAM은
Terraform으로 선언하고, proxy 활성화는 소스 관리되는 로컬 gcloud 스크립트로 수행한다.
스크립트는 연결 설치 완료·proxy enabled를 확인하며 매 bootstrap에서 미충족 시 중단한다.
이는 Terraform이 해당 필드의 drift를 감지한다는 의미가 아니다.

Argo repository 자격 증명은 ESO GCRAccessToken generator의 Google OAuth 토큰으로
갱신한다. Workload Identity 전용 KSA/GSA를 사용하고 JSON 서비스 계정 키/PAT를
Git·Terraform state에 넣지 않는다. Git proxy는 프로젝트 범위 읽기 전용 역할이며
지원하지 않는 resource.name 조건을 넣지 않는다. 검토한 GitOps link 하나를 운영하고
추가 연결 시 접근 범위 확대를 검토한다. AR 권한은 charts 저장소 읽기로 제한한다.
ESO/Argo bootstrap은 Bastion이 담당하며 업무 앱은 이후 Argo만 관리한다.

## 게시와 활성화

Artifact Registry는 기존 images/mirror/charts 세 저장소를 재사용한다. Argo CD와
Argo 내부 Redis 이미지·Argo Helm 차트를 미러 목록에 추가한다. 외부 chart dependency와
Helm hook 이미지도 오프라인 렌더로 확인한다. 릴리스는 고정 버전·digest를 사용한다.

GitHub Actions는 OIDC WIF로 GCP의 전용 게시 서비스 계정을 사용한다. issuer, 조직·저장소
ID, main, workflow 경로를 제한한다. 환경 승인은 저장소 관리자가 설정한다. GCP 게시 실패가
AWS 배포를 막지 않도록 별도 workflow로 검사·게시한다. 게시만으로 DR 앱을 켜지 않는다.

대기 values는 appEnabled=false다. 앱 활성화 values 생성은 실시간 Cloud SQL primary
확인과 운영자 쓰기 권한 확인을 요구한다. 노드 증설 자체는 앱을 활성화하지 않는다.
GitOps를 관리 주체로 전환하면 기존 service.py의 helm apply를 차단하여 소유자가 겹치지 않는다.

## 검증과 PoC 경계

이번 작업: 별도 로컬 브랜치, Terraform validate/mock tests, Python tests,
실제 Helm chart 렌더, workflow 정적 검사, 신규 코드 독립 리뷰. PR/push/merge와
클라우드 apply·DB 승격·DNS 전환은 포함하지 않는다. 요청의 실제 DR PoC 질문에는
준비 조건과 재현 가능한 실행·증거 절차를 제공한다.

실계정 검증 순서: GitHub 설치 승인 → Terraform 기반/연결 → proxy 검증 → 이미지/차트
게시 → 노드 기동 → ESO/Argo bootstrap → 토큰 만료를 넘는 갱신 확인 → Git 수정에 따른
동기화 → 0-node 재기동 → 업무 검증. DB 파일 동기화와 전체 데이터의 전환·복귀는
기존 합성 CDC 성공과 구분한다. failover/failback 리허설은 전용 데이터·DNS로 수행한다.

AWS 접근 실패를 자동 DR 신호나 데이터 손실 0의 증거로 삼지 않는다. GCP의 마지막
반영 위치·파일 manifest·허용 RPO·writer fencing 증거를 사용한다. Failback은 GCP에서
생긴 신규 데이터를 AWS에 옮긴 뒤 하나의 writer만 허용한다. 승격한 DB를 replica로
단순 되돌리는 Terraform toggle을 만들지 않는다.
