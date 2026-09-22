# GCP 운영 방식 일관성 보완

> 실행: executing-plans 스킬로 기존 작업 트리에서 순차 구현한다.

**Goal:** AWS의 선언형 설정·검증·이미지 준비·사람 승인 배포 방식을 GCP DR에 맞춘다.
**Architecture:** Terraform 리소스 주소/기존 이름은 보존한다. 클러스터는 YAML + Bastion/gcloud, 앱은 GitOps, state는 GCS다.
**Tech Stack:** Terraform Google 7.46.1, Python 3.11, PyYAML 6.0.3, GitHub Actions, Packer.
**Spec:** 사용자의 AWS 방식 일관성 요청과 직전 비교표. GCP Observability 확장은 제외한다.

## 범위와 제약
- 클라우드 apply/PoC/push/PR/merge를 실행하지 않는다.
- AWS·GCP state를 합치지 않고 기존 resource/module 주소를 유지한다.
- DR 판단·DB 승격·DNS·failback은 수동이다.
- 새 Datadog/OTel/대시보드 구성은 제외한다. 기존 SQL 경보·복제 검증은 임의 삭제하지 않는다.
- 일반 인터넷 egress를 운영망에 추가하지 않는다. 이미지 제작은 독립된 사전 준비 환경이다.

## 작업
- [x] 1. GCP PR CI: 무자격 증명 Python/TF mock 검증, 의존성 고정, AWS workflow와 분리.
- [x] 2. cluster YAML: 애드온/Gateway/보안/기본 로그 정책을 명시, 파서 검증과 동일 명령 회귀 검사. 기존 JSON 호환.
- [x] 3. Bastion 제작: 고정 입력·도구 묶음 해시 검증·Packer 템플릿·검증 런북. 실제 이미지 제작은 별도 실행.
- [x] 4. 파일/이름 규칙: 목적별 파일명, outputs 분리, 기존 이름을 보존하는 공통 labels.
- [x] 5. GitOps YAML: 생성기와 모든 소비자/테스트를 함께 수정. 이미지 게시 뒤 새 PR만 제안하고 merge는 사람.
- [x] 6. 보안/복구: 생성용 Bastion 권한을 선택적으로 축소, Cloud Armor 관리형 규칙, Filestore 백업 운영 코드. DR writer 절차는 런북.
- [x] 7. 검증: Python 회귀, TF fmt/validate/mock plans, workflow lint, 차트 렌더. 최종 리뷰 및 남은 실환경 경계 기록.
- [x] 8. 운영 입력: `kdt4-4`의 비민감 확정값과 동적값을 분리하고, PoC 값·비밀값·중복 CIDR을 거부하며 단계별 준비 상태를 표시.

## 검토할 실패 조건
기존 tfvars/JSON 재사용, YAML 오타로 설정 누락, DR 대기 중 앱 활성화, 닫힌/수정된 PR 재사용,
이미지 제작 시 자격 증명 잔존, 백업 실패 시 오래된 사본 삭제, readonly 단계에서 create 필요 상황.

## 기록
- 기준: 기존 YAML 전환 작업을 보존한다. 스크립트는 검증/실행기로 유지하며 자체 Kubernetes CRD를 도입하지 않는다.
- 버전 정책: 리전에서 제공하는 정확한 GKE 버전은 사전 조회해 설정한다. 존재하지 않는 버전을 임의로 고정하지 않는다.
- Ruling: 이미지 제작/보안·백업/EMR 제안은 파일 소유권이 분리돼 parallel-agents 스킬로 병렬 구현했다. 최종 별도 읽기 리뷰에서 차단 이슈 없음.
- Ruling: Filestore enhanced backup 지원/예약 실행 주체가 미확정이므로 수동 backup + retention 검토를 구현했다. 예약 백업과 동일하다고 주장하지 않는다.
- 검증: Python 127 + plan 정책 10 + 차트 16 + GitOps 12 + EMR 27 = 192. TF mock 7 + 68 = 75. 두 root validate, fmt, actionlint, Packer fmt/validate 통과.
- Bastion 이미지 제작: bootstrap이 운영 DR VPC와 연결되지 않은 전용 VPC·subnet·Packer/임시 VM 신원·IAP SSH 경계를 소유한다. 제작 VM은 공인 IP·기본 경로·NAT·Private Google Access 없이 오프라인 bundle만 받아 최대 1시간 실행 후 삭제된다.
- 실제 apply/이미지 build/publish/PR/merge/클라우드 동작 검증은 수행하지 않았다.
- 운영 입력 재검증: infra Python 131, plan 정책 10, 차트 16, GitOps 12, EMR GCP 27 통과. Bootstrap 7 + DR 68 Terraform test 통과(정책 검사는 실제 plan이 생성된 Bootstrap 6개를 집계).
