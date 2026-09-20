# GCP Pilot Light GitOps Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. 각 단계의 변경·검증 결과를 이 문서에 기록한다.

**Goal:** AWS와 같은 chart/values 분리와 수동 승인을 GCP의 사설 GitOps 경로에 적용한다.
**Architecture:** 로컬 Terraform → Bastion GKE/Argo bootstrap → Developer Connect Git + AR OCI → Argo sync. 대기 시 노드 0, DB/파일 복제 유지.
**Tech Stack:** Terraform 1.16, google 7.46.1, Python 3.11, Helm 3.19, ESO 2.10.0, Argo CD, GitHub Actions OIDC.
**Spec:** ../specs/2026-09-21-gcp-pilot-light-gitops-design.md

## Global Constraints

- 기존 AWS/GCP 리소스 이름·state·main 변경 없음. 새 브랜치만 사용.
- 앱 실행과 DB write authority를 분리하며 승격·DNS는 자동 실행하지 않음.
- NAT·일반 인터넷 egress·장기 GCP 키 추가 없음.
- 검증 성공과 실계정 PoC 성공을 구분.

## Review Focus

- 토큰 만료 후 재시작: ESO 재발급이 Git 읽기보다 먼저 가능해야 한다.
- 미승격 DB: 앱 활성화 생성과 기존 Helm 경로 모두 차단해야 한다.
- 기존 Helm release: 이름/PV 보존, 두 관리자의 동시 reconciliation 금지.
- CI 재실행: immutable artifact 덮어쓰기와 검증 없는 재사용 금지.
- DR: AWS 조회 불가에서 원본 확인을 필수로 요구하지 않으며 failback 데이터 손실 금지.

## Task 1: Terraform Git connection and publishing identity

Files: gcp/modules/45-gitops/*, gcp/environments/dr/26-gitops-variables.tf,
33-gitops.tf, outputs.tf; gcp/modules/10-network/20-dns.tf;
gcp/00-bootstrap/20-services.tf, 50-github-oidc.tf, variables.tf, outputs.tf.
Interfaces: output gitops_handoff (project/region/connection/repository/GSA/registries);
GitHub WIF provider and repository-scoped publisher service accounts.

- [x] RED: mock tests for disabled resources, read-only project Git IAM / repository AR IAM, post-cluster WI binding,
  GitHub main/workflow restriction, third-party DNS with unchanged egress.
- [x] Implement optional connection/link stages, read-only IAM and bootstrap WIF.
- [x] GREEN: Terraform fmt/validate/tests and existing network/data tests.

## Task 2: GitOps chart ownership and private Argo bootstrap

Files: gitops charts/emr-gcp-dr, gcp/bootstrap, gcp/argocd, envs/gcp-dr,
gcp/scripts, gcp/tests; infra gcp/scripts/gitops.py, git_connection.py, service.py.
Interfaces: Terraform output + pinned release → generated GitOps checkout values/bootstrap;
ESO-generated Argo repo Secrets; GCP Application has AR chart and proxy Git values sources.

- [x] RED: render tests for no AWS/public image, standby without workloads, GCR refresh,
  no public Argo Service, preserved resource names, primary and context guards.
- [x] Move chart to GitOps; implement validation/generation/bootstrap commands and ownership guard.
- [x] GREEN: actual Helm render of app/ESO/Argo and Python tests, 0-node command plan review.

## Task 3: Independent GCP artifact publishing

Files: EMR .github/workflows/gcp-artifacts.yml and helper/tests;
GitOps .github/workflows/gcp-artifacts.yml, gcp/scripts/publish.py and tests.
Interfaces: tested frontend/API OCI artifacts and versioned charts/mirror manifest in AR.

- [x] RED: publication only on main with explicit publish, no AWS credential calls,
  immutable conflict detection, no cluster/DNS/PR merge permissions.
- [x] Implement WIF, build/scan and artifact publication with digest evidence and rerun handling.
- [x] GREEN: helper tests, actionlint, chart render; cloud publish is not performed here.

## Task 4: DR rehearsal readiness and documentation

Files: infra gcp/scripts/dr_readiness.py, tests/test_dr_readiness.py,
docs/gitops-pilot-light.md, docs/failover-failback-poc.md and current README/runbooks.

- [x] RED: reject missing replication/files/artifacts/fencing/approval; distinguish failover from failback.
- [x] Implement offline evidence validation and stage-specific checklists without destructive cloud calls.
- [x] GREEN: positive/negative tests including AWS inaccessible and GCP new writes before failback.
- [x] Independent whole-change review and relevant final test suite; record remaining live prerequisites.

## Execution ledger

- Branch infra: feat/gcp-pilot-light-gitops from b59cca1 plus preserved existing GCP HA/VPN work.
- Branch gitops: feat/gcp-pilot-light-gitops from current main 2f391f1.
- Baseline: infra gcp/tests, 80 tests pass. EMR GCP compatibility branch contains main d0d80f4.
- Git proxy enabled field absent in pinned google and google-beta provider schema/docs; activation is
  explicitly tracked in a source-controlled gcloud script and verified on every bootstrap.
- Branch emr: feat/gcp-pilot-light-gitops from bb0f43c, retaining Redis TLS/CA and AI-off compatibility.
- Final Python verification: infra 96 + policy 9 + cross-repo Helm 16, GitOps 12, EMR 4 = 137 passed.
- GCP Terraform: bootstrap 5 + dr 62 mock plans passed; 135 + 1151 resource/output changes checked.
- Preserved AWS changes: 3 roots validate; dev 2 + prod 80 mock plans passed without AWS access.
- Pinned upstream chart checksums/package, bootstrap dry-run, Compose config and both actionlint checks passed.
- Independent review: fixed ESO oversized CRD apply with SSA; removed unsupported Developer Connect
  resource.name condition. Project reader scope and future link-access implications are documented.
- Docker engine unavailable: actual new image build/scan/Compose execution is unverified. Cloud publishing,
  IAM/Git proxy fetch, credential renewal, 0-node restore, business failover/failback remain live PoC work.
- No PR, push, merge, cloud apply, DB promotion or DNS switch performed.
