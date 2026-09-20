# 코드 검증 기록 — 2026-09-20

기준 AWS main: `cbfaf13893c4865888de6ab681c02a4969ec3854`. 변경 범위는 `gcp/`이며 기존 AWS 코드·workflow를 수정하지 않았습니다.

| 검사 | 결과 |
| --- | --- |
| Python handoff·GKE 운영·smoke | 34개 통과 |
| Terraform plan 정책 검사 자체의 회귀 테스트 | 7개 통과 |
| Bootstrap Terraform mock | 2개 통과 |
| DR Terraform mock | 23개 통과 |
| mock plan의 리소스/출력 정책 검사 | Bootstrap 44개, DR 230개 resource change 검사 통과 |
| Terraform fmt/validate | 두 root 통과 |
| 기존 AWS Python 회귀 테스트 | 356개 통과 |

검증 도구: Terraform 1.16.0, lock된 Google Provider 7.46.1, Python 3.12.14. 실제 GCP 자격 증명 없이 mock provider로 실행했습니다. 운영 스크립트 CLI의 handoff 생성·create/standby/smoke dry-run도 확인했습니다.

초기 Windows 검사에서 PyYAML 접근 권한과 Git 작업 트리 소유자 차이로 발생한 실행 환경 문제는 의존성 접근 및 프로세스 범위의 `safe.directory` 설정으로 해결했습니다. 이를 위해 AWS 코드를 수정하지 않았습니다.

코드 리뷰에서 발견한 두 문제를 회귀 테스트로 재현하고 수정했습니다.

- 구버전 Ready Pod가 새 Pod의 준비 실패를 가릴 수 있던 rollout 판정: 전체/갱신/Ready/Available replica 일치를 확인합니다.
- NAP가 켜진 클러스터가 standby 뒤 노드를 다시 만들 수 있던 문제: NAP 활성 상태의 클러스터 재사용·조작을 거절합니다.

Bastion 고정 내부 IP, Filestore 초기 소유권 설정용 관리자 /32, Basic Filestore의 export 대역 중복 금지, 외부 SQL의 사설 source 주소·민감값 출력 금지도 검사했습니다.

재실행:

```sh
python gcp/scripts/validate.py --init
```

**미수행:** 실제 Terraform apply, GKE 생성, VPN/복제 시작, OCI 게시, 앱 배포, failover/failback 업무 PoC. 계정별 API/IAM·quota·이미지 준비·앱/GitOps 연동 검증은 [런북](runbook.md)에 따릅니다. 코드 검증 결과를 운영 DR 준비 완료로 해석하지 않습니다.
