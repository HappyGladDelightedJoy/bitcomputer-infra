# AWS–GCP 연결 구현 및 PoC

Spec: `../specs/2026-09-20-aws-gcp-replication-poc-design.md`

1. AWS VPN 모듈, prod 연결, RDS 전용 SG/ROW 설정. Terraform mock plan에서 기본 비활성·네 터널·사설 반환 경로·잘못된 입력 거부를 먼저 확인하고 구현한다.
2. 기존 GCP primary를 보존하는 선택적 복제 검증 모듈과 재실행 가능한 복제 운영 스크립트. 범위/계정/대상 검증 및 실패 시 중단을 테스트한다.
3. 실계정 preflight, GCP gateway → AWS VPN → GCP tunnels 순서로 reviewed saved plan 적용. 문제가 생기면 코드/입력을 수정하고 다시 plan한다.
4. RDS 합성 데이터와 TLS 복제 계정 준비, Cloud SQL 외부 replica 생성, 선택적 초기 적재/CDC 검증. 지연·무결성 증거를 기록한다.
5. 양측 Terraform 최종 plan과 회귀 테스트, 전체 변경의 독립 리뷰, 결과/실패 원인/잔여 제한 보고.

실행은 현재 작업 공간에서 진행한다. 이전 미커밋 GCP 작업을 보존한다. 테스트 결과와 실제 리소스 검증을 분리해 기록한다. 현재 사용자 요청은 코드 작성과 PoC 실행 승인으로 간주하고 같은 승인을 다시 요청하지 않는다.
