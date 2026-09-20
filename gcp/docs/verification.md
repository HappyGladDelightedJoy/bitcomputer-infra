# 코드 검증 기록 — 2026-09-20

기준 AWS main: `cbfaf13893c4865888de6ab681c02a4969ec3854`. 변경 범위는 `gcp/`이며 기존 AWS 코드·workflow를 수정하지 않았습니다.

| 검사 | 결과 |
| --- | --- |
| Python handoff·GKE 운영·미러링·배포·smoke | 49개 통과 |
| Terraform plan 정책 검사 자체의 회귀 테스트 | 9개 통과 |
| Helm 실제 렌더: GCP 앱 차트·ESO 2.10.0 | 10개 통과 |
| Bootstrap Terraform mock | 2개 통과 |
| DR Terraform mock | 27개 통과 |
| mock plan의 리소스/출력 정책 검사 | Bootstrap 46개, DR 464개 resource change 검사 통과 |
| Terraform fmt/validate | 두 root 통과 |
| 기존 AWS Python 회귀 테스트 | 기반 브랜치 단계에서 356개 통과; 이후 변경도 gcp/에 한정 |

검증 도구: Terraform 1.16.0, lock된 Google Provider 7.46.1, Python 3.12.14, Helm 3.19.0, PyYAML 6.0.3. 실제 GCP 자격 증명 없이 mock provider로 실행했습니다. 운영 스크립트 CLI의 handoff 생성·create/standby/smoke dry-run도 확인했습니다. Resource change 수는 테스트 시나리오를 합한 값이며 실제 배포 리소스 수가 아닙니다.

ESO 2.1.0 이미지에서 수정 가능한 Critical `CVE-2026-33186`이 확인되어 2.10.0으로 올렸습니다. 검증한 2.10.0 이미지 digest는 `sha256:7881e1d92c771428f4f180f607b7418515a577094f911fd72cd8740f0234450e`이며 수정 가능한 Critical은 0개입니다. 남은 High 2개는 이번 검증의 수용 기준에 포함했습니다. 실제 2.10.0 차트 렌더에서 controller·webhook·cert-controller 세 Deployment가 모두 같은 미러 digest를 사용함을 확인했습니다.

초기 Windows 검사에서 PyYAML 접근 권한과 Git 작업 트리 소유자 차이로 발생한 실행 환경 문제는 의존성 접근 및 프로세스 범위의 `safe.directory` 설정으로 해결했습니다. 이를 위해 AWS 코드를 수정하지 않았습니다.

코드 리뷰에서 발견한 두 문제를 회귀 테스트로 재현하고 수정했습니다.

- 구버전 Ready Pod가 새 Pod의 준비 실패를 가릴 수 있던 rollout 판정: 전체/갱신/Ready/Available replica 일치를 확인합니다.
- NAP가 켜진 클러스터가 standby 뒤 노드를 다시 만들 수 있던 문제: NAP 활성 상태의 클러스터 재사용·조작을 거절합니다.

Bastion 고정 내부 IP, Filestore 초기 소유권 설정용 관리자 /32, Basic Filestore의 export 대역 중복 금지, 외부 SQL의 사설 source 주소·민감값 출력 금지도 검사했습니다. 서비스 확장에서는 모듈 주소 이동, 인증서·Cloud Armor, Redis CA/SQL Proxy 설정, 프론트에 DB secret 미주입, replica 배포 차단, 활성 릴리스의 prepare 덮어쓰기 거절, namespace 불일치 거절을 검증했습니다.

연계 EMR 브랜치 `feat/gcp-dr-redis-tls`의 Redis 인증·TLS 관련 30개 검사는 통과했습니다. API 전체 308개 중 3개 실패·1개 skip이 있었고, 실패 3개는 변경 전 코드에서도 동일하게 재현했습니다. 환자 생성 테스트의 필수 내원번호 누락/기대 상태 불일치 2개와 대기 등록 테스트의 DeptRepository mock 누락 1개입니다. 이번 Redis 변경에서 수정하지 않았으며 전체 API suite가 통과했다고 주장하지 않습니다.

최종 리뷰의 JDBC MySQL 8.4 인증 옵션, HTTPS Secure 쿠키, GKE 접근 로그 샘플링 단위 문제는 렌더 테스트 세 개로 먼저 재현했습니다. 설정을 수정한 뒤 전체 차트 검사 10개를 다시 통과했습니다. SQL Proxy 사설 IP·TLS 연결 경계는 유지합니다. 실제 신규 DB 사용자 인증, HTTPS 로그인 쿠키, 요청별 Cloud Logging 수신은 배포 리허설에서 확인해야 합니다.

재실행:

```sh
python gcp/scripts/validate.py --init
# PyYAML을 설치하고 검토한 ESO 2.10.0 차트를 준비한 뒤:
python gcp/scripts/validate.py --helm helm --eso-chart PATH_TO_UNPACKED_ESO_CHART
```

**미수행:** 실제 Terraform apply, GKE 생성, VPN/복제 시작, OCI 게시, 앱 배포, failover/failback 업무 PoC. 계정별 API/IAM·quota·이미지 준비·앱/GitOps 연동 검증은 [런북](runbook.md)에 따릅니다. 코드 검증 결과를 운영 DR 준비 완료로 해석하지 않습니다.
