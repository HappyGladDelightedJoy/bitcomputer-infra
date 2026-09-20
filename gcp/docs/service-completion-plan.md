# GCP DR 서비스 연결 구현 계획

기준: 사용자가 승인한 로컬 Terraform → IAP Bastion → gcloud GKE 방식과 AI를 제외한 수동 DR. AWS와 같은 모듈 호출 구조로 정리하고, 기반 리소스에서 앱 서비스 제공까지 연결한다.

## 제약

- 변경은 기존 `feat/gcp-dr-pilot-light`의 `gcp/`에 한정한다. PR·merge·클라우드 apply는 하지 않는다.
- 기존 AWS 리소스, 파일, 다른 저장소의 기존 브랜치를 변경하지 않는다. 사용자 추가 승인으로 EMR `feat/gcp-dr-redis-tls`에 최소 Redis AUTH/TLS 호환성과 테스트를 추가한다.
- GCS bootstrap/DR 두 state를 유지한다. GKE·Kubernetes·Helm은 Terraform에서 생성하지 않는다.
- NAT, 공인 Node/Bastion IP, 일반 인터넷 egress, 자동 DB 승격·DNS 전환은 넣지 않는다.
- 민감 값은 Secret Manager/Kubernetes Secret으로 전달하며 생성 산출물·로그에 복사하지 않는다.
- 실제 계정 배포 검증과 정적·모의 검증을 구분한다.

## Task 1: AWS와 일관된 Terraform 모듈 구조

Ownership: `gcp/modules/**`, `gcp/environments/dr/**` only.

- AWS `environments/prod/30-modules.tf` 및 `modules/20-security`, `30-data`, `40-platform`, `50-app`, `60-observability`의 책임을 확인한다.
- 기존 root 직접 리소스를 `20-security`(서비스 계정·IAM·IAP·OS Login·WI), `40-platform`(Bastion·고정 내부 IP), `50-app`(파일 버킷·Secret Manager와 접근 권한), `60-observability`(SQL CPU 경보)로 옮긴다.
- 기존 `20-vpn` 디렉터리는 `25-vpn`으로 변경하되 `module.vpn` 주소를 유지한다. network 내 PGA/PSA 구성은 유지한다.
- root는 AWS처럼 `30-modules.tf`에서 모듈을 조합한다. 기존 root 리소스는 `moved` 선언으로 이동해 파괴·재생성을 방지한다.
- security의 인스턴스 수준 IAP/OS Login 역할은 platform의 이름/zone이 아닌 동일한 입력 이름으로 참조하고, Terraform 종속성은 별도 instance-access 모듈 또는 graph cycle 없는 안전한 구조로 만든다. 전역 ADMIN으로 권한을 넓히지 않는다.
- 기존 handoff shape 및 모든 변수 기본값을 보존한다. 민감 값·역할 권한·방화벽 범위를 확대하지 않는다.
- module outputs 연결, mock tests 및 plan policy를 새 주소에 맞춘다. 기존 주소→새 주소 이동이 전부 포함되는지 검증한다.
- Terraform fmt/init-backend=false/validate/test, GCP 정책 테스트를 실행하고 결과를 보고한다. 커밋은 담당 파일만, push는 하지 않는다.

## Task 2: 배포 경로 및 GCP 진입점

Ownership: 주 작업에서 Task 1과 겹치지 않는 scripts/deployment/tests/docs를 먼저 구현하고 Terraform 추가는 Task 1 이후 진행한다.

- 현재 GitOps 차트와 EMR DR 코드에서 실제 필요한 서비스·포트·경로·DB·Redis·PDF 의존성을 확인한다.
- 고정한 차트 산출물을 Artifact Registry에서 사용하는 DR values와 ESO·파일 PVC·Gateway/HTTPRoute 설정을 작성한다. 배포는 AI/MQ/Arango 없이 핵심 기능에 한정한다.
- 프로젝트/이미지/차트/도메인 입력을 검증하는 생성·배포 도구를 작성한다. 기본은 계획 출력이며 실동작은 명시적 실행 인자로만 허용한다.
- 글로벌 HTTPS LB용 IP, 인증서 연결, 최소 보안 정책을 Terraform 또는 검증된 Kubernetes 정책으로 연결한다. DNS 전환은 수동이다.
- Google API 접근과 관리형 데이터 접근, 사용자 인바운드를 구분해 문서화한다.
- 원본 차트와 결합한 Helm 렌더링 및 구성 계약 테스트를 수행한다. 기존 차트·앱에 별도 수정이 필요한 제약은 정확하게 기록한다.

## Task 3: 배포·데이터 검증·운영 문서

- AWS/GCP 리소스 대응과 네트워크/인증/데이터 흐름을 정리한다.
- DB 사용자·TLS·Redis 인증·파일 권한·기존 데이터 복제·앱 초기화 등 서비스 시작의 필수 입력을 검증한다.
- standby에서 activation, 핵심 업무 확인, 수동 failover/failback 절차 및 사전 검증 항목을 실행 명령으로 제공한다.
- 전체 테스트와 최종 리뷰 후 기존 기능 브랜치에만 게시한다. 테스트만으로 실계정 복제·복구가 검증됐다고 표현하지 않는다.

## Task 4: 승인된 EMR 최소 호환성 수정

- 별도 EMR 브랜치에서 Redis 수동 factory를 Boot의 인증/TLS 설정과 연결한다.
- 기본값은 기존 연결을 유지한다. GCP CA 모드는 검증된 trust bundle을 요구하며 trust-all은 허용하지 않는다.
- 기본 연결, AUTH, SSL bundle, CA 및 FULL 검증, 잘못된 설정, 실제 로컬 TLS 거부를 테스트한다.
- 기존 전체 API 테스트 실패가 있으면 baseline과 비교하고 변경 때문에 생긴 실패와 구분한다.
