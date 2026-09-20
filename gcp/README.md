# GCP DR — 로컬 Terraform + Bastion GKE 운영

AWS 운영 방식과 맞춰 로컬에서 Terraform을 실행하고, IAP로 접속한 Bastion에서 GKE를 생성·관리합니다. AWS 코드는 그대로 두며 GCP state는 GCS에 저장합니다.

| 대상 | 생성·관리 주체 | Pilot Light에서 유지 |
| --- | --- | --- |
| API, state/tools GCS, Artifact Registry 3개 | `00-bootstrap` Terraform | 유지 |
| VPC, Private Google Access, PSA, IAM, Bastion | `environments/dr` Terraform | 유지 |
| HA VPN, Cloud SQL 외부 복제, Redis, Filestore | 같은 DR state의 선택 모듈 | 필요한 서비스를 사전에 켜고 유지 |
| GKE Standard regional cluster / default-pool | Bastion의 `scripts/cluster.py` → gcloud | 클러스터 유지, 노드 0개 |
| 앱, ESO, Gateway/HTTPRoute, PVC | Bastion의 kubectl/Helm, 별도 GitOps 차트 | 사전 리허설 후 선언 유지 |
| DB 승격·Route 53 변경·역방향 데이터 이관 | 운영자 | 자동 실행하지 않음 |

노드가 0개여도 GKE 제어 영역, SQL, VPN, 저장소 등은 비용이 발생합니다. API·DB·인증서·이미지·데이터 복제를 처음 준비하는 작업은 장애 전에 끝내야 합니다.

```text
gcp/
├─ 00-bootstrap/          # GCS와 Registry, API
├─ modules/
│  ├─ 10-network/         # VPC, DNS, PSA, firewall
│  ├─ 20-vpn/             # GCP HA VPN, BGP allowlist
│  └─ 30-data/            # Cloud SQL, Redis, Filestore
├─ environments/dr/      # IAM, Bastion, data 및 기본 알림 연결
├─ deployment/           # GKE 설정 예제
├─ scripts/              # handoff, GKE 운영, read-only smoke, 검증
├─ tests/                # Python 단위 테스트
└─ docs/runbook.md        # 최초 구축 → 대기 → failover → failback
```

State는 `gcp/bootstrap`, `gcp/dr` 두 prefix로 분리합니다. GKE는 Terraform state 밖에서 gcloud가 관리하므로 `terraform destroy`가 GKE를 정리하지 않습니다. 같은 GKE를 Terraform에 중복 선언하지 마세요.

## 실행 전 준비

1. 과금이 연결된 GCP 프로젝트, 배포 담당자의 API·IAM·리소스 생성 권한.
2. Terraform `>= 1.16, < 2.0`, Python 3.11 이상, Google Cloud CLI.
3. gcloud·kubectl·GKE auth plugin·Helm·Python이 설치된 **고정 Bastion 이미지**. [이미지 준비](docs/bastion-image.md)를 먼저 읽습니다.
4. 프로젝트 ID, 운영자 계정/그룹, AWS와 겹치지 않는 CIDR.
5. 실제 DR에는 AWS VPN peer 설정, RDS 복제 계정/초기 적재, GCP용 앱 values와 이미지·차트 게시가 추가로 필요합니다.

[단계별 런북](docs/runbook.md)에 로컬 PowerShell과 Bastion Linux 명령을 분리했습니다. `terraform.tfvars.example`, `backend.hcl.example`, `deployment/dr.json.example`을 복사해 계정 값을 입력합니다. 예제는 실제 계정 설정이 아닙니다.

## 코드 검증

저장소 루트에서 다음을 실행합니다. `--init`은 Terraform Registry의 provider 다운로드만 수행합니다. Terraform 테스트는 mock provider를 사용합니다.

```sh
python gcp/scripts/validate.py --init
```

Provider가 이미 준비됐다면 `--init`을 생략합니다. [검증 기록](docs/verification.md)에 범위와 결과를 남겼습니다. 운영 스크립트는 `--execute`가 없으면 API를 호출하지 않고 명령만 보여줍니다. 실제 변경에는 `--confirm-project`가 필요합니다.

이 코드의 검증 성공은 **실제 계정의 생성 완료, 복제 완료 또는 업무 DR 성공을 의미하지 않습니다.** 실제 준비 완료 기준은 런북의 리허설 항목입니다. AWS main, 기존 workflow, EMR/GitOps 저장소를 변경하거나 PR을 자동 생성하지 않습니다.
