# GCP DR: AWS 설계 의도 반영

사용자 승인: 2026-09-20, 변경 진행. PoC는 진행하지 않는다.

## 목표와 경계

AWS가 중단되고 Route 53만 남아도 GCP의 핵심 업무를 수동으로 활성화할 수 있게 한다. AI·MQ·ArangoDB는 DR 배포에서 제외한다. GKE는 기존 방식대로 Bastion의 gcloud로 관리하고 Terraform은 로컬에서 실행한다. bootstrap/dr의 GCS state 분리와 AWS 폴더 구조를 유지한다.

이번 작업은 코드·예제·운영 절차 및 로컬 검증이다. 클라우드 적용, PoC, 복제 시작, DB 쓰기·승격, DNS 변경, 이미지 게시, Git push/PR/merge는 하지 않는다. 현재 PoC 리소스와 개인 설정을 건드리지 않는다.

## 설계

- 신규 운영 DR의 데이터 기본값은 Cloud SQL REGIONAL, Redis STANDARD_HA, Filestore REGIONAL이다. 단일 존 PoC는 명시적 override로 유지할 수 있다. 기존 리소스의 tier/location 변경은 별도 마이그레이션이며 삭제 보호를 풀지 않는다.
- SQL과 Redis는 서로 다른 두 존을 지정할 수 있다. Filestore REGIONAL의 location은 region이고 정적 PV의 CSI handle도 이를 사용한다. 기존 zone 기반 입력은 호환한다.
- 활성 앱은 최소 2 replicas, PDB, HPA를 사용한다. 존 분산은 장애 존으로의 고정을 만들지 않도록 설정하고 hostname 분산도 고려한다. HPA 활성 시 Deployment replicas를 생략한다. 신규 예제는 3존 Node Pool과 활성화 후 autoscaling을 사용하고 standby는 autoscaling 중지 후 0으로 만든다.
- 공개 진입점은 기존 GKE Gateway → GCP 외부 HTTPS ALB + Certificate Manager + Cloud Armor다. Cloud CDN은 기본 업무 DR의 필수 요소가 아니다. 기존 private node/API, Google API 전용 경로, NAT 없음은 유지한다.
- AWS RDS → Cloud SQL은 VPN + PSA를 통한 native external replication을 준비한다. DMS는 추가하지 않는다. GCP의 source representation 생성과 실제 초기 적재/복제 시작을 구분한다.
- 복제 준비 도구는 로컬 JSON 증거를 검증하고 API 요청 계획만 만든다. 실행 기능은 제공하지 않는다. RDS source endpoint와 private IP 변경, ROW binlog/retention/권한/TLS, 초기 적재 방식별 GTID 요구, VPN 왕복 경로/PSA 범위를 점검한다. 성공을 주장할 live 상태가 없으면 미확인으로 남긴다.
- 복제본에 쓰기 앱을 배포하지 못하는 기존 가드를 유지한다. Failover와 failback은 쓰기 권한 fencing, 복제 완료/손실 판단, 파일 검증, 앱 준비, 수동 DNS 전환 순서다. Terraform의 sql_role 변경을 승격으로 오해하지 않도록 한다.
- SQL 복제 지연·오류·데이터 미수신을 SQL instance 단위로 관측할 설정을 추가한다. 클라우드 경보는 전환 판단 자료이며 자동 DR을 실행하지 않는다.
- 파일/PDF·Redis·시크릿·이미지는 DB binlog에 포함되지 않는다. 파일 동기화와 검증은 별도 절차이며, 이번에는 실제 전송하지 않는다. AR에 frontend/API, SQL Proxy/ESO, DR/ESO OCI chart를 사전 게시한다.

## 검증과 완료 조건

Terraform fmt/validate/mock tests, 렌더한 Helm YAML의 HA/PDB/HPA/CSI 경로, Python 복제 준비 검증을 로컬에서 실행한다. 기존 테스트가 유지되어야 한다. 변경 리뷰에서 중요한 결함을 해결한다. 실환경 HA·복제 지연·failover/failback 검증은 추후 PoC로 분리하고 완료로 표시하지 않는다.
