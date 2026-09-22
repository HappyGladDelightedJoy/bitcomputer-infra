# AWS 운영 방식과 GCP DR의 일관성

기준: `feat/gcp-pilot-light-gitops`의 로컬 변경. 실제 apply, 이미지 build/publish,
GitHub PR 생성, DR 전환은 실행하지 않았다. GCP Observability 확장은 범위에서 제외했다.

| 항목 | 변경 내용 | 실환경에서 남는 확인 |
|---|---|---|
| 클러스터 설정 | `gke/cluster-dr.yaml`에 노드·확장·생성 버전·애드온·보안·시스템 신호를 명시 | 해당 리전의 정확한 버전 선택, DR 생성·failback 삭제 |
| PR 검증 | `gcp-validate.yml`에서 Python·TF validate/mock plan 수행, 클라우드 인증 없음 | main 필수 검사 지정은 GitHub 설정에서 별도 수행 |
| Bastion 이미지 | bootstrap 전용 VPC·SA·IAP + 고정 base image + 해시 검증 offline bundle + Packer | 실제 승인된 base/bundle, 새 VM 부팅·IAP·NFS·GKE 확인 |
| 파일 규칙 | root `20-locals.tf`, `40-outputs.tf`, 목적별 모듈 파일명, 변수/output 분리 | 이름 변경만으로 리소스를 이동하지 않음. 실제 plan 확인 |
| 공통 메타데이터 | DR provider에 project/environment/managed_by/team labels | 지원 리소스의 label 변경이 plan에 나타날 수 있음 |
| GitOps 파일 | `.yaml`의 JSON 표현을 일반 YAML로 생성/읽기 | 기존 JSON형 YAML 및 JSON 운영 설정 호환 유지 |
| 앱 게시 연결 | 검증·게시 성공 후 두 앱 digest + revision만 새 GitOps PR로 제안 | `gcp-dr`의 GitHub App 설정, 실제 main revision 초기화, 사람 병합 |
| Bastion 권한 | create/operations 선택. operations는 GKE create/delete 제외 | 별도 Kubernetes RBAC와 resize/bootstrap 검증 후 전환 |
| WAF | Cloud Armor SQLi/XSS 사전 정의 규칙, 기본 preview | 정상 업무 오탐·공격 매칭 확인 후 enforce 선택 |
| 파일 백업 | 수동 생성·READY 확인·보존 후보 검토 도구 | 실제 복원 검증, 예약 실행 주체와 지원 서비스 선택 |

## 보존한 경계

- AWS Terraform 코드/CI/state는 변경하지 않는다. GCP 리소스 주소와 `var.name`을 보존한다.
- GCS state 두 root, Private Google Access/PSA, IAP, 자체 Argo CD, Artifact Registry를 유지한다.
- NAT/일반 인터넷 egress를 운영 VPC와 이미지 빌드 VPC 모두에 추가하지 않는다. 제작 VM은 IAP SSH로 오프라인 bundle만 받는다.
- GCP AI/MQ는 제외한다. `appEnabled`·DB 승격·Route 53·failback은 이미지 PR이 변경하지 않는다.
- 새 Datadog/Collector/APM/대시보드는 추가하지 않는다. 기존 SQL 경보와 복제 증거 점검은 임의 삭제하지 않는다.
- 시스템 로그/SYSTEM 메트릭은 기존 운영 진단 설정이다. 필요 시 YAML의 SYSTEM/NONE을 선택한다.

## 같아지지 않는 부분

Terraform apply가 AWS와 같이 DR 철거와 분리된 제작 VPC·subnet·identity·firewall을 만든다. GCP에서 이미지 생성은 관리형 Image Builder pipeline 대신 고정한 Packer 레시피를 운영자가 명시적으로 실행하므로, Terraform apply 자체가 완성 image를 생성하지는 않는다.
Filestore 수동 백업 도구도 AWS Backup의 일일 예약 정책과 같지 않다. 예약 작업은
계정의 enhanced backups 지원 또는 별도 runner를 결정한 뒤 구성해야 한다.
둘 다 검증하지 않은 자동화를 완료 상태로 표시하지 않는다.

GCP 이미지 게시 시작은 수동 workflow_dispatch로 유지한다. 이후 PR 제안만 자동화하며
병합은 사람이 한다. 같은 SHA의 거절된 제안을 되살리지 않고, 새로운 SHA는 main에서
새 브랜치로 제안한다. 오래된 열린 PR은 운영자가 정리하고 최신 검증을 확인한다.
동일 revision을 강제로 다시 제안하거나 과거 revision으로 롤백하는 것은 별도 수동 PR이다.

## 실제 적용 순서

1. 로컬 검사와 PR 검토를 완료한다. 현재 작업은 PR을 생성하지 않는다.
2. 현 GCP state/tfvars와 비교한 plan으로 label/WAF/선택한 IAM 변경을 검토한다.
3. 실제 base/bundle로 Bastion 이미지 제작·테스트 후 고정 이미지 경로를 선택한다.
4. GKE YAML 버전 선택, handoff 생성, Bastion 도구 의존성 확인 후 클러스터 절차를 수행한다.
5. GitOps의 실제 주소·revision과 GitHub App environment 설정을 확인하고 게시→PR 제안을 검증한다.
6. 필요하면 operations IAM과 WAF enforcement를 별도 plan으로 적용하고 확인한다.
7. 파일 백업·복원과 전체 failover/failback PoC는 승인된 별도 실행으로 진행한다.

참조: [클러스터 YAML](../gke/README.md), [Bastion 이미지](bastion-image.md),
[보안·백업](security-backup.md), [GitOps](gitops-pilot-light.md).
