# 코드 검증 기록

## 2026-09-21 — Pilot Light 사설 GitOps

세 저장소의 로컬 `feat/gcp-pilot-light-gitops` 브랜치에서 검증했다. infra는 기존 GCP HA/VPN 작업을 보존하고, GitOps는 main `2f391f1`을 기준으로, EMR은 main `d0d80f4`를 포함하는 Redis TLS 브랜치를 기준으로 작업했다. 아래 결과는 새 GitOps 경로의 코드 검증이며 실계정 배포 성공을 뜻하지 않는다.

| 검사 | 결과 |
|---|---|
| infra GCP Python 전체 | 96개 통과 |
| Terraform 리소스/출력 정책 검사 회귀 테스트 | 9개 통과 |
| infra→GitOps 앱/ESO Helm 통합 렌더 | 16개 통과 |
| GCP bootstrap/dr Terraform validate·fmt·mock | 5 + 62개 plan 통과 |
| 보존한 AWS VPN/RDS 변경 포함 회귀 검사 | 3개 root validate, dev 2 + prod 80개 mock plan 통과 |
| mock plan 리소스/출력 정책 | 135 + 1,151개 변경 검사 통과; 실제 리소스 수가 아님 |
| GitOps 앱/ESO/Argo 실제 차트 렌더·게시 계약 | 12개 통과 |
| EMR 게시·workflow 계약 | 4개 통과 |
| 신규 workflow actionlint | EMR/GitOps 모두 통과 |
| 고정 차트 다운로드·checksum·앱 chart package | 실제 실행 통과 |
| Bootstrap 명령 dry-run / DR Compose config | 통과; cloud/Docker 실행은 하지 않음 |

도구: Python 3.11.15, PyYAML 6.0.3, Terraform 1.16.0, Google provider 7.46.1, Helm 3.19.0, actionlint 1.7.12. Python 검사 합계는 137개이며 위 Terraform plan 수와 별개다.

독립 코드 리뷰의 두 문제는 실패하는 검사로 재현한 뒤 수정했다. ESO 2.10.0의 큰 CRD 때문에 ESO Application에만 `ServerSideApply=true`를 적용했다. Developer Connect가 지원하지 않는 `resource.name` IAM 조건은 제거하고 프로젝트 범위의 좁은 Git proxy reader 역할을 사용했다. 특정 link에만 제한된 IAM 권한이라고 표현하지 않으며, 추가 link를 만드는 경우 읽기 범위를 재검토하도록 런북을 수정했다.

**실행하지 못했거나 이번 검증에 포함하지 않은 것:** 로컬 Docker 엔진이 실행되지 않아 새 workflow의 실제 이미지 빌드·DR Compose 기동·스캔은 실행하지 못했다. GitHub Actions 실행, AR push, Terraform apply, Developer Connect 실접속, 70분 이상 토큰 갱신, 노드 0 재기동, 앱 업무 및 failover/failback도 미실행이다. GitOps example values에는 테스트용 프로젝트와 digest가 있으므로 그대로 배포하지 않는다. 실계정 조건은 [GitOps 런북](gitops-pilot-light.md)과 [PoC 절차](failover-failback-poc.md)에 기록했다.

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
- NAP가 켜진 클러스터가 standby 뒤 노드를 다시 만들 수 있던 문제: NAP 활성 상태의 클러스터 재사용·조작을 거절합니다.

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
