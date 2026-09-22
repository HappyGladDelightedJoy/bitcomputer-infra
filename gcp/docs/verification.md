# 코드 검증 기록

## 2026-09-21 — PoC 제외 코드 완성 검증

GCP DR에 AWS보다 추가된 관측 stack은 범위에서 제외했다. `60-observability` 모듈과 root의 별도 alert policy 입력·호출·mock test를 제거했으며, GKE의 `SYSTEM` 로그·메트릭과 Shielded VM integrity monitoring처럼 플랫폼 기본 운영 신호만 유지했다. 검증 스크립트는 기존 실제 apply 작업 폴더의 원격 backend 메타데이터를 읽지 않도록 root별 임시 `TF_DATA_DIR`에서 `init -reconfigure -backend=false`를 실행한다.

| 검사 | 결과 |
|---|---|
| infra GCP Python | 137개 통과 |
| Terraform plan 정책 | 10개 통과 |
| Terraform Bootstrap | validate, 6 mock plan·226 resource change 정책 통과 |
| Terraform DR | validate, 64 mock plan·1,422 resource change 정책 통과 |
| Packer | 1.14.0/googlecompute 1.2.6 fmt·validate 통과 |
| GitOps GCP 계약·Helm | 12개 통과, `emr-gcp-dr` lint 통과 |
| EMR GCP 게시·PR 제안 계약 | 27개 통과 |
| GCP workflow actionlint | EMR·GitOps 통과 |

앞서 bootstrap 47개 리소스 apply와 `emr-platform-bastion-20260921-v1` 이미지 build·부팅 검증을 완료해 immutable image self-link를 운영 입력에 기록했다. 이번 단계에서는 GCP 리소스 apply, GKE/앱 배포, VPN·복제, failover/failback 업무 PoC를 실행하지 않았다.

## 2026-09-21 — 운영 입력 분리

팀 공용 `kdt4-4`의 비민감 고정값을 `deployment/operations-inputs.json`에 모으고, Bastion image·VPN·RDS source·GKE build·이미지 digest는 실환경에서 새로 얻기 전까지 null/빈 값으로 유지했다. 입력 검사는 비밀 필드, PoC 리소스명, AWS/GCP CIDR 중복, 변경 가능한 image family와 태그 기반 이미지 입력을 거부한다. 계정별 backend·Packer·release/전환 파일은 Git ignore 회귀 검사로 보호한다.

| 검사 | 결과 |
|---|---|
| infra GCP Python | 131개 통과 |
| Terraform plan 정책 | 10개 통과 |
| Terraform fmt/validate/test | Bootstrap 7 + DR 68개 통과; 정책 검사는 실제 plan이 생성된 Bootstrap 6개를 집계 |
| infra→GitOps 실제 Helm 렌더 | 16개 통과 |
| GitOps GCP 계약 | 12개 통과 |
| EMR GCP 게시·PR 제안 계약 | 27개 통과 |

최초 코드 검증 때는 사용자 ADC가 만료돼 실제 GCP 조회를 수행하지 않았다. 이 문단의 `ready`는 당시 입력 형식 준비 상태만 뜻하며 apply 성공이나 리소스 존재를 뜻하지 않았다.

ADC 재인증 뒤 `kdt4-4`를 조회해 과거 PoC와 분리된 새 운영 state를 사용했다. `asia-northeast3` Regular 기본 GKE build `1.35.8-gke.1036000`을 기록했다. Bootstrap plan은 47 create, 0 change, 0 destroy였고 금지 리소스·공인 VM·일반 egress·과도한 IAM·비보호 bucket이 없는지 정책 검사를 통과한 뒤 apply와 GCS state 이전을 완료했다. plan/apply 파일은 ignored build 경로에만 저장했다. AWS CLI 자격 증명은 없어 RDS·VPN 동적 입력은 계속 차단 상태다.

## 2026-09-21 — Pilot Light 사설 GitOps

세 저장소의 로컬 `feat/gcp-pilot-light-gitops` 브랜치에서 검증했다. infra는 기존 GCP HA/VPN 작업을 보존하고, GitOps는 main `2f391f1`을 기준으로, EMR은 main `d0d80f4`를 포함하는 Redis TLS 브랜치를 기준으로 작업했다. 아래 결과는 새 GitOps 경로의 코드 검증이며 실계정 배포 성공을 뜻하지 않는다.

| 검사 | 결과 |
|---|---|
| infra GCP Python 전체 | 127개 통과 |
| Terraform 리소스/출력 정책 검사 회귀 테스트 | 10개 통과 |
| infra→GitOps 앱/ESO Helm 통합 렌더 | 16개 통과 |
| GCP bootstrap/dr Terraform validate·fmt·mock | 7 + 68개 plan 통과 |
| 보존한 AWS VPN/RDS 변경 포함 회귀 검사 | 3개 root validate, dev 2 + prod 80개 mock plan 통과 |
| mock plan 리소스/출력 정책 | 226 + 1,493개 변경 검사 통과; 실제 리소스 수가 아님 |
| GitOps 앱/ESO/Argo 실제 차트 렌더·게시 계약 | 12개 통과 |
| EMR 게시·workflow 계약 | 4개 통과 |
| 신규 workflow actionlint | EMR/GitOps 모두 통과 |
| 고정 차트 다운로드·checksum·앱 chart package | 실제 실행 통과 |
| Bootstrap 명령 dry-run / DR Compose config | 통과; cloud/Docker 실행은 하지 않음 |

도구: Python 3.11.15, PyYAML 6.0.3, Terraform 1.16.0, Google provider 7.46.1, Helm 3.19.0, actionlint 1.7.12. Python 검사 합계는 137개이며 위 Terraform plan 수와 별개다.

추가된 Bastion 이미지 제작 경계는 bootstrap이 별도 custom VPC·subnet·전용 Packer/임시 VM 서비스 계정·IAP SSH·전체 egress deny를 소유한다. Packer 1.14.0과 googlecompute 1.2.6으로 `fmt`와 `validate`를 통과했다. 검토한 오프라인 bundle의 27,637개 파일을 검증해 이미지를 만들고 새 VM에서 `check-system`을 통과했으며, OS Login 임시 키와 Packer 임시 VM·disk를 정리했다.

독립 코드 리뷰의 두 문제는 실패하는 검사로 재현한 뒤 수정했다. ESO 2.10.0의 큰 CRD 때문에 ESO Application에만 `ServerSideApply=true`를 적용했다. Developer Connect가 지원하지 않는 `resource.name` IAM 조건은 제거하고 프로젝트 범위의 좁은 Git proxy reader 역할을 사용했다. 특정 link에만 제한된 IAM 권한이라고 표현하지 않으며, 추가 link를 만드는 경우 읽기 범위를 재검토하도록 런북을 수정했다.

**이번 검증에 포함하지 않은 것:** 로컬 Docker 엔진을 이용한 새 workflow의 실제 앱 이미지 빌드·DR Compose 기동·스캔, GitHub Actions 실행, AR push, Developer Connect 실접속, 70분 이상 토큰 갱신, 노드 0 재기동, 앱 업무 및 failover/failback은 실행하지 않았다. Bootstrap apply와 Bastion 이미지 build 결과는 위 최신 항목에 별도로 기록했다. GitOps example values에는 테스트용 프로젝트와 digest가 있으므로 그대로 배포하지 않는다. 실계정 조건은 [GitOps 런북](gitops-pilot-light.md)과 [PoC 절차](failover-failback-poc.md)에 기록했다.

## 2026-09-20 — HA·복제 준비 당시 기록

기준 AWS main: `cbfaf13893c4865888de6ab681c02a4969ec3854`. 이번 HA·복제 준비 변경은 기존 GCP 작업 커밋 `b59cca1b6fd4e66a4fbab574a72952c6bf7af853`을 기준으로 검증합니다. 구현은 `gcp/`에 한정하고 설계·작업 계획 문서를 추가했으며 기존 AWS 코드·workflow는 수정하지 않았습니다.

| 검사 | 결과 |
| --- | --- |
| Python handoff·GKE 운영·미러링·배포·smoke·복제 준비 | 70개 통과 |
| Terraform plan 정책 검사 자체의 회귀 테스트 | 9개 통과 |
| Helm 실제 렌더: GCP 앱 차트·ESO 2.10.0 | 16개 통과 |
| Bootstrap Terraform mock | 2개 통과 |
| DR Terraform mock | 53개 통과 |
| mock plan의 리소스/출력 정책 검사 | Bootstrap 46개, DR 761개 resource change 검사 통과 |
| Terraform fmt/validate | 두 root 통과 |
| 기존 AWS Python 회귀 테스트 | 기반 브랜치 단계에서 356개 통과; 이후 변경도 gcp/에 한정 |

검증 도구: Terraform 1.16.0, lock된 Google Provider 7.46.1, Python 3.12.14, Helm 3.19.0, PyYAML 6.0.3. 실제 GCP 자격 증명 없이 mock provider로 실행했습니다. 기반 브랜치에서 운영 스크립트 CLI의 handoff 생성·create/standby/smoke dry-run도 확인했습니다. Resource change 수는 테스트 시나리오를 합한 값이며 실제 배포 리소스 수가 아닙니다.

이번 추가 검증은 REGIONAL SQL·Filestore와 STANDARD_HA Redis, 기존 단일 존 선택값, 인스턴스별 복제 경보, 활성 앱의 HPA·PDB·분산 배치, region/zone CSI handle 호환성을 포함합니다. REGIONAL 버전 경계 테스트만 임시 차트에 실제 서버 버전 정보를 주입합니다. Helm 3.19의 `--kube-version`이 GKE build를 제거하기 때문이며, 운영 차트에는 우회 옵션이 없습니다. 실제 driver 마운트는 미검증입니다.

복제 준비 검사 19개는 실제 CLI의 누락/미확인 증거 거절, 원본 DB 범위, GTID·권한 차이, 안전한 API 요청 본문, 민감값 비출력, 파일 덮어쓰기 방지를 확인합니다. Windows 혼합 구분자 UNC 경로 우회는 순수 경로 검사로 재현하고 수정했습니다. 네트워크 경로를 열지 않았습니다. 묶음 검증의 Python 68개 통과 후 이 수정과 회귀 테스트를 추가해 전체 Python 70개를 다시 통과했으며, Terraform·차트 코드는 그 사이 변경하지 않았습니다.

ESO 2.1.0 이미지에서 수정 가능한 Critical `CVE-2026-33186`이 확인되어 2.10.0으로 올렸습니다. 검증한 2.10.0 이미지 digest는 `sha256:7881e1d92c771428f4f180f607b7418515a577094f911fd72cd8740f0234450e`이며 수정 가능한 Critical은 0개입니다. 남은 High 2개는 이번 검증의 수용 기준에 포함했습니다. 실제 2.10.0 차트 렌더에서 controller·webhook·cert-controller 세 Deployment가 모두 같은 미러 digest를 사용함을 확인했습니다.

초기 Windows 검사에서 PyYAML 접근 권한과 Git 작업 트리 소유자 차이로 발생한 실행 환경 문제는 의존성 접근 및 프로세스 범위의 `safe.directory` 설정으로 해결했습니다. 이를 위해 AWS 코드를 수정하지 않았습니다.

코드 리뷰에서 발견한 두 문제를 회귀 테스트로 재현하고 수정했습니다.

- 구버전 Ready Pod가 새 Pod의 준비 실패를 가릴 수 있던 rollout 판정: 전체/갱신/Ready/Available replica 일치를 확인합니다.
- NAP가 켜진 클러스터가 관리 범위를 벗어나는 문제: NAP 활성 상태의 클러스터 재사용·조작을 거절합니다.

Bastion 고정 내부 IP, Filestore 초기 소유권 설정용 관리자 /32, Basic Filestore의 export 대역 중복 금지, 외부 SQL의 사설 source 주소·민감값 출력 금지도 검사했습니다. 서비스 확장에서는 모듈 주소 이동, 인증서·Cloud Armor, Redis CA/SQL Proxy 설정, 프론트에 DB secret 미주입, replica 배포 차단, 활성 릴리스의 prepare 덮어쓰기 거절, namespace 불일치 거절을 검증했습니다.

연계 EMR 브랜치 `feat/gcp-dr-redis-tls`의 Redis 인증·TLS 관련 30개 검사는 통과했습니다. API 전체 308개 중 3개 실패·1개 skip이 있었고, 실패 3개는 변경 전 코드에서도 동일하게 재현했습니다. 환자 생성 테스트의 필수 내원번호 누락/기대 상태 불일치 2개와 대기 등록 테스트의 DeptRepository mock 누락 1개입니다. 이번 Redis 변경에서 수정하지 않았으며 전체 API suite가 통과했다고 주장하지 않습니다.

기반 브랜치 리뷰의 JDBC MySQL 8.4 인증 옵션, HTTPS Secure 쿠키, GKE 접근 로그 샘플링 단위 문제는 렌더 테스트 세 개로 먼저 재현했습니다. 설정을 수정한 뒤 당시 차트 검사 10개를 다시 통과했습니다. SQL Proxy 사설 IP·TLS 연결 경계는 유지합니다. 실제 신규 DB 사용자 인증, HTTPS 로그인 쿠키, 요청별 Cloud Logging 수신은 배포 리허설에서 확인해야 합니다.

재실행:

```sh
python gcp/scripts/validate.py --init
# PyYAML을 설치하고 검토한 ESO 2.10.0 차트를 준비한 뒤:
python gcp/scripts/validate.py --helm helm --eso-chart PATH_TO_UNPACKED_ESO_CHART --gcp-chart PATH_TO_GITOPS/charts/emr-gcp-dr
```

**이번 변경에서 미수행:** 실제 Terraform apply, GKE 생성, VPN/복제 시작, OCI 게시, 앱 배포, failover/failback 업무 PoC. 앞서 수행한 GCP 단독 업무 PoC 결과는 별도이며, 새 HA 설정과 실제 RDS 복제까지 검증한 결과가 아닙니다. 계정별 API/IAM·quota·이미지 준비·앱 연동 검증은 [런북](runbook.md)에 따릅니다. 코드 검증 결과를 운영 DR 준비 완료로 해석하지 않습니다.
# 2026-09-21 AWS 운영 방식 일관성 보완

로컬 `feat/gcp-pilot-light-gitops` 변경의 검증 결과다. 이전 결과는 아래에 보존한다.

- Python: infra 127, plan 정책 10, 실제 Helm 차트 렌더 16, GitOps 12, EMR GCP 27 — 합계 192 통과.
- Terraform: bootstrap 7 + DR 68 = 75 mock plans, 두 root validate 및 fmt 통과. 클라우드 자격 증명 없는 검사다.
- 새 infra GCP workflow와 EMR GCP workflow actionlint 통과.
- Packer 1.14.0/googlecompute 1.2.6 fmt 및 validate 통과. 이미지 build는 하지 않았다.
- 별도 리뷰: GitOps YAML 8개 의미 동일, Terraform 파일 이동의 기존 주소 보존, 중대/중요 차단 이슈 없음.
- AWS 경로와 기존 AWS CI의 diff 없음. 신규 GCP Observability 리소스 없음.
- 실제 IAM/WAF/Git proxy·OCI 접근, 게시/PR 생성, 이미지 부팅, 백업 복원은 미검증.
## 2026-09-22 — DMS·Cloud SQL 생명주기 정합성

DMS `demote-destination`이 기존 Cloud SQL destination을 read replica로 전환하면서 자동 백업을 끄는 실제 동작을 Terraform 선언에 반영했다. `ignore_changes`, `-target`, `-refresh=false`, state 수동 편집은 사용하지 않았다. 하나의 `dms_lifecycle_phase`가 `PREPARED`, `REPLICATING`, `PROMOTED`를 구분하며 SQL 백업 정책과 DMS desired state를 함께 결정한다.

| 검사 | 결과 |
|---|---|
| GCP Python 전체 | 151개 통과 |
| DMS 시작·승격 plan 정책 | 18개 통과 |
| DR Terraform test | 45개 통과 |
| 공식 `gcp/scripts/validate.py --init` | Bootstrap 6개, DR 45개 mock plan과 리소스·출력 정책 통과 |
| Terraform fmt·validate | 통과 |
| `kdt4-4` 실제 remote state plan | 0 add, DMS job 1 change, 0 destroy; Cloud SQL 변경 0건 |
| 실제 plan 전용 정책 | `NOT_STARTED → RUNNING` DMS job 한 건만 허용해 통과 |

실제 plan은 현재 Cloud SQL `READ_REPLICA_INSTANCE`와 자동 백업 비활성 상태를 새 선언이 그대로 수용하는지 확인했다. 저장된 plan은 apply하지 않았으므로 검증 시점의 DMS job은 계속 `NOT_STARTED`다. 승격 뒤 백업 복원 정책은 합성 plan 테스트로 확인했으며 실제 승격은 수행하지 않았다.
