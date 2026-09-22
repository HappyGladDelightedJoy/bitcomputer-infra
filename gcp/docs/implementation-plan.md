# GCP DR Implementation Plan

> 실행 방식: 합의한 설계를 이 작업에서 구현하고 검증한다. Terraform 부분은 subagent-driven-development로 분리하고, 운영 스크립트와 통합 검증은 주 작업에서 진행한다.

**Goal:** AWS 운영 방식과 일관된 GCP Pilot Light 기반 코드와 안전한 수동 운영 도구를 추가한다.
**Architecture:** 로컬 Terraform 두 root, IAP Bastion, 별도 gcloud GKE 관리. AWS 파일·워크플로는 수정하지 않는다.
**Tech Stack:** Terraform 1.16, Google Provider 7.x, Python 표준 라이브러리, gcloud/kubectl/Helm.
**Spec:** [design.md](design.md)

## Global Constraints

- 변경은 `gcp/` 아래로 제한한다. 기존 AWS 코드와 다른 저장소를 수정하지 않는다.
- 새 브랜치에만 push한다. PR·merge·클라우드 apply를 실행하지 않는다.
- 주석은 제약과 의도를 설명할 때만 간결하게 작성한다.
- backend는 GCS, Google API 인증은 ADC. 키 파일을 생성·커밋하지 않는다.
- NAT·공인 VM IP·인터넷 설치 스크립트·자동 DB 승격·자동 DNS 전환을 넣지 않는다.
- GKE/노드 풀 Terraform 리소스와 Kubernetes/Helm Provider를 추가하지 않는다.
- 민감한 값은 출력·handoff·로그에서 제외한다.

## Task 1: Terraform roots and modules

Files: `gcp/00-bootstrap/**`, `gcp/modules/**`, `gcp/environments/dr/**`.

- [x] 기존 AWS 파일 작성 형식과 승인된 handoff 인터페이스를 확인한다.
- [x] mock plan 테스트로 NAT/공인 IP 금지, 데이터 보호, 선택 기능, handoff 계약을 정의한다.
- [x] bootstrap 버킷·API·Registry와 GCS backend 예시를 작성한다.
- [x] network/VPN/data 모듈과 DR root의 IAM·Bastion·기본 알림을 작성한다.
- [x] VPN은 GCP 측만, 실제 AWS 피어 입력 전에는 터널을 생성하지 않는다.
- [x] fmt, init -backend=false, validate, Terraform mock tests를 수행한다.
- [x] 비밀값 없는 output과 기존 AWS 무변경을 확인하고 task 보고서를 남긴다.

## Task 2: Handoff and cluster operations

Files: `gcp/deployment/**`, `gcp/scripts/{common,handoff,cluster,smoke,validate}.py`, `gcp/tests/**`.

- [x] 실제 JSON fixture로 handoff 변환·보안 필드 제거·프로젝트 불일치 거절 테스트를 먼저 작성한다.
- [x] JSON 출력 생성기를 구현한다. 알 수 없는 입력은 그대로 전달하지 않는다.
- [x] 실행 인자 배열과 임시 fake gcloud 응답으로 create/activate/standby 오류 경로 테스트를 작성한다.
- [x] argv 기반 실행, dry-run 기본값, 프로젝트 확인, 조회 실패 구분, regional 노드 수 설명을 구현한다.
- [x] smoke는 읽기 전용 Kubernetes/API 검사를 하고 결과 누락을 성공으로 취급하지 않는다.
- [x] Python 표준 라이브러리 unittest와 모의 CLI를 실행한다.

## Task 3: Runbook and integration

Files: `gcp/README.md`, `gcp/docs/{runbook,bastion-image}.md`, `gcp/.gitignore`.

- [x] bootstrap → GCS 이전 → 기반 apply → 이미지·도구 준비 → handoff → GKE → 업무 검증 순서와 명령을 작성한다.
- [x] AWS 측 VPN·RDS 복제 조건, 시크릿 채우기, 앱/차트 GCP 수정 범위를 명시한다.
- [x] failover/failback의 수동 승인·쓰기 차단·RPO 확인·역동기화·축소 순서를 작성한다.
- [x] Terraform 두 root와 Python 전체 검사, AWS baseline 회귀 검사를 수행한다.
- [x] 최종 코드 리뷰와 secret/diff 검사를 수행한다. PR·merge·apply 없이 새 브랜치만 게시 대상으로 삼는다.
