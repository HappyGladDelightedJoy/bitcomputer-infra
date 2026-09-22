# GCP DR — 로컬 Terraform + Bastion GKE 운영

AWS 운영 방식과 맞춰 로컬에서 Terraform을 실행하고, IAP로 접속한 Bastion에서 GKE를 생성·관리합니다. AWS 코드는 그대로 두며 GCP state는 GCS에 저장합니다.

이미 Pilot Light를 구축했다면 [AWS 방식 로컬 실행](docs/local-operations.md)으로 입력을 한 번 등록하고 단계별 plan/apply → Bastion GKE → 후속 apply → GitOps를 진행할 수 있습니다. 인증서·Git 연결 사전 준비는 선택 사항이며 DB 승격·GitOps 병합·DNS 전환은 수동입니다.

[AWS 방식 일관성 보완](docs/aws-consistency.md)에 YAML·CI·이미지·GitOps·보안·백업 변경과 남은 실환경 확인을 정리했습니다. GCP Datadog/OTel 관측 확장은 제외합니다.

현재 배포 기준은 [Pilot Light 사설 GitOps 런북](docs/gitops-pilot-light.md)입니다. 앱 차트는 GitOps 저장소로 이동했고, Bastion은 ESO/Argo 초기 설치만 수행한 뒤 Argo가 앱·ESO를 관리합니다. [업무·failover·failback PoC](docs/failover-failback-poc.md)에서 실계정 검증의 전제와 순서를 구분합니다.

| 대상 | 생성·관리 주체 | Pilot Light에서 유지 |
| --- | --- | --- |
| API, state/tools GCS, Artifact Registry 3개, Bastion 이미지 전용 VPC·IAM | `00-bootstrap` Terraform | 유지 |
| VPC, Private Google Access, PSA, IAM | `environments/dr` Terraform | 유지 |
| HA VPN, 빈 Cloud SQL destination, Google DMS 연속 복제 | 같은 `gcp/dr` state의 Pilot Light 모듈 | 장애 전 생성·동기화 유지 |
| Bastion, Redis, Filestore | 같은 state의 활성화 모듈 | 평상시 없음, DR 선언 후 1차 apply로 생성 |
| GKE Standard regional cluster / default-pool | Bastion의 `scripts/cluster.py` → gcloud | 평상시 없음, DR 때 생성하고 failback 뒤 삭제 |
| 글로벌 IP·인증서·Cloud Armor | DR Terraform의 platform 모듈 | IP·Cloud Armor는 DR 후 생성. 인증서는 선택적으로 사전 준비, DNS 전환은 수동 |
| Git 연결·읽기 IAM | DR `45-gitops` 모듈 + proxy 활성화 스크립트 | 연결·승인은 사전 준비 가능. GKE WI 연결은 클러스터 생성 후 |
| 앱, ESO, Gateway/HTTPRoute, PVC | Argo CD, GitOps `charts/emr-gcp-dr` | GKE 생성 뒤 bootstrap, appEnabled는 사람이 승인 |
| DB 승격·Route 53 변경·역방향 데이터 이관 | 운영자 | 자동 실행하지 않음 |

엄격한 Pilot Light에서는 GKE 제어 영역과 Bastion도 유지하지 않습니다. SQL·VPN·DMS·저장소 비용은 계속 발생합니다. API, 이미지·차트, 시크릿·파일 복구 자산과 데이터 복제 준비는 장애 전에 끝내고, GKE·edge·GitOps 런타임은 DR 선언 후 만듭니다.

DMS와 Cloud SQL은 `PREPARED → REPLICATING → PROMOTED` 생명주기를 함께 사용합니다. DMS가 destination을 read replica로 바꾸는 동안 Terraform도 자동 백업을 끈 복제본 상태를 선언하고, 승격 뒤 별도 검증 plan으로 자동 백업을 복원합니다. 자세한 명령과 허용 변경 범위는 [런북](docs/runbook.md)을 따릅니다.

```text
gcp/
├─ 00-bootstrap/          # GCS, Registry, API, Bastion 이미지 제작망·IAM
├─ modules/
│  ├─ 10-network/         # VPC, DNS, PSA, firewall
│  ├─ 20-security/        # IAM, WI, IAP·OS Login
│  ├─ 25-vpn/             # GCP HA VPN, BGP allowlist
│  ├─ 30-sql/             # 비공개 Cloud SQL destination
│  ├─ 35-dms/             # AWS RDS → Cloud SQL 초기 적재·CDC
│  ├─ 40-platform/        # Bastion, HTTPS IP·인증서·Cloud Armor
│  ├─ 45-gitops/          # Developer Connect·Git/OCI reader
│  ├─ 50-app/             # 앱 파일 GCS, Secret Manager
│  ├─ 65-redis/           # 활성화 시 Memorystore
│  └─ 66-filestore/       # 활성화 시 공유 파일 저장소
├─ environments/dr/      # 30~34 Pilot Light, 60~90 활성화, 단일 gcp/dr state
├─ gke/cluster-dr.yaml   # AWS eksctl YAML에 대응하는 클러스터 설정 템플릿
├─ deployment/dr/        # 같은 gcp/dr state에 적용할 pilot-light/activation 스위치
├─ deployment/           # 릴리스/DR 증거 입력 예제; 차트는 GitOps 소유
├─ scripts/              # handoff, GKE, 미러링, ESO 설정, 앱 배포, smoke
├─ tests/                # Python 단위 테스트
└─ docs/runbook.md        # 최초 구축 → 대기 → failover → failback
```

State는 `gcp/bootstrap`, `gcp/dr` 두 prefix로 분리합니다. Pilot Light와 activation은 별도 state가 아니라 같은 `gcp/dr` state에 서로 다른 입력 overlay를 적용합니다. GKE는 Terraform state 밖에서 gcloud가 관리하므로 failback 때 `cluster.py delete`를 별도로 실행해야 하며, 같은 GKE를 Terraform에 중복 선언하지 않습니다.

## 실행 전 준비

1. 과금이 연결된 GCP 프로젝트, 배포 담당자의 API·IAM·리소스 생성 권한.
2. Terraform `>= 1.16, < 2.0`, Python 3.11 이상, PyYAML 6.0.3, Google Cloud CLI.
3. gcloud·kubectl·GKE auth plugin·Helm·Python이 설치된 **고정 Bastion 이미지**. [이미지 준비](docs/bastion-image.md)를 먼저 읽습니다.
4. 프로젝트 ID, 운영자 계정/그룹, AWS와 겹치지 않는 CIDR.
5. 실제 DR에는 AWS VPN peer 설정, RDS 복제 계정/초기 적재, DB 사용자/시크릿/파일 이관, 이미지·차트 사전 게시가 필요합니다.
6. EMR의 `feat/gcp-dr-redis-tls` 수정이 포함된 검증 이미지를 사용합니다. 기존 host/port 전용 Redis 연결 코드는 AUTH/TLS를 사용하지 못합니다.

[단계별 런북](docs/runbook.md)에 로컬 PowerShell과 Bastion Linux 명령을 분리했습니다. `terraform.tfvars.example`, `backend.hcl.example`, `gke/cluster-dr.yaml`을 복사해 계정 값을 입력합니다. 예제는 실제 계정 설정이 아닙니다. [클러스터 YAML](gke/README.md)은 프로젝트 운영 스키마이며 `kubectl apply` 대상이 아닙니다.

팀 공용 `kdt4-4`의 비민감 확정값과 실환경에서 새로 조회할 값은 [운영 입력](docs/operational-inputs.md)으로 분리했습니다. 이 파일은 Terraform이 자동 적용하지 않으며 비밀값을 저장하지 않습니다.

[AWS/GCP 모듈·통신 비교](docs/network-and-modules.md)와 [서비스 배포 런북](docs/service-deployment.md)에 PGA/PSA, Gateway → 앱 → 데이터 흐름과 배포 명령을 정리했습니다. 클러스터 생성만으로 업무 배포가 끝나지 않습니다.

[AWS 의도 반영·DR 준비 경계](docs/aws-intent-and-dr-readiness.md)에 다중 존 데이터/앱 구성, 기존 PoC 이관 주의점, DB 밖의 파일·세션·산출물 준비를 정리했습니다. [복제 준비](docs/replication-preparation.md)는 오프라인 입력 검사와 요청 계획 작성 단계이며 실제 복제를 시작하지 않습니다.

## 코드 검증

저장소 루트에서 다음을 실행합니다. `--init`은 Terraform Registry의 provider 다운로드만 수행합니다. Terraform 테스트는 mock provider를 사용합니다.

```sh
python gcp/scripts/validate.py --init
```

Provider가 이미 준비됐다면 `--init`을 생략합니다. [검증 기록](docs/verification.md)에 범위와 결과를 남겼습니다. 일반 운영 스크립트는 `--execute`가 없으면 API를 호출하지 않고 명령만 보여줍니다. 실제 변경에는 `--confirm-project`가 필요합니다.

`replication_poc.py`와 기존 복제 결과는 native external replica로 수행했던 **과거 PoC 증거**입니다. 현재 운영 설계는 `35-dms`의 Google Database Migration Service를 사용하며, 이 스크립트로 운영 복제를 시작하지 않습니다.

[2026-09-20 AWS–GCP 연결·초기 적재·CDC 실측 결과](docs/aws-gcp-replication-poc-result.md)를 별도로 기록했습니다. 이 결과는 앱 전체 failover/failback 완료를 의미하지 않습니다.

차트 검사는 Python 환경에 PyYAML 6.0.3을 설치하고 공식 ESO 2.10.0 차트를 미리 받은 뒤 함께 실행합니다. 설치/다운로드는 인터넷이 있는 제작 환경에서 수행합니다.

```sh
python gcp/scripts/validate.py --helm helm --eso-chart PATH_TO_EXTERNAL_SECRETS_CHART --gcp-chart PATH_TO_GITOPS/charts/emr-gcp-dr
```

이 코드의 검증 성공은 **실제 계정의 생성 완료, 복제 완료 또는 업무 DR 성공을 의미하지 않습니다.** 실제 준비 완료 기준은 런북의 리허설 항목입니다. 세 저장소의 `feat/gcp-pilot-light-gitops` 브랜치에서 작업하며 기존 AWS main/workflow는 유지합니다. PR·merge는 수행하지 않습니다.
