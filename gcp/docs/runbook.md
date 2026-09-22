# GCP DR 구축·운영 런북

이미 Pilot Light를 구축한 운영자의 반복 입력을 줄이는 경로는 [AWS 방식 로컬 실행](local-operations.md)을 참고합니다. 기존 모듈과 state를 사용하며 아래 수동 명령과 섞어 실행하지 않습니다.

> 2026-09-21: 이 문서의 직접 Helm 배포는 기존 호환 경로입니다. 새 배포는 [사설 GitOps 런북](gitops-pilot-light.md)을 따릅니다. Argo 인수 후 같은 앱/ESO를 Helm으로 변경하지 않습니다.

로컬 Terraform → GCP Bastion → gcloud GKE → kubectl/Helm 순서입니다. 아래 `PROJECT_ID`와 예제값은 실제 프로젝트 값으로 바꿉니다. **이 문서는 코드 검증 결과와 실제 배포 성공을 구분합니다.** 최초 구축 뒤 업무 리허설까지 마쳐야 DR 준비가 끝납니다.

## 1. 로컬 인증과 입력값

팀 공용 프로젝트의 확정값과 아직 확인할 동적값은 [GCP DR 운영 입력](operational-inputs.md)에서 먼저 확인합니다. `operations_inputs.py status`가 준비되지 않은 단계를 보여주며, 과거 PoC의 이미지·VPN·RDS 주소를 복사하지 않습니다.

로컬 PC에 Terraform 1.16 이상, Python 3.11 이상, gcloud를 준비합니다. 프로젝트 생성·과금 연결·Service Usage API 및 배포 담당자의 권한은 선행 조건입니다. 서비스 계정 JSON 키를 만들지 않고 사용자 ADC를 사용합니다. 실행자는 API 활성화, Compute/Network/DNS, Service Networking, VPN, SQL/Redis/Filestore, Storage/Artifact Registry, IAM/Secret Manager/IAP 리소스 생성·정책 변경 권한이 필요합니다. Bastion 운영자 권한과 Terraform 배포자 권한은 다릅니다.

로컬 PowerShell, 저장소 루트:

```powershell
$drProject = 'PROJECT_ID'
python -m pip install -r gcp/requirements.txt
gcloud auth login
gcloud config set project $drProject
gcloud auth application-default login
gcloud auth application-default set-quota-project $drProject
gcloud services enable serviceusage.googleapis.com --project=$drProject

Copy-Item gcp/00-bootstrap/terraform.tfvars.example gcp/00-bootstrap/terraform.tfvars
Copy-Item gcp/environments/dr/terraform.tfvars.example gcp/environments/dr/terraform.tfvars
Copy-Item gcp/gke/cluster-dr.yaml gcp/gke/cluster-dr.local.yaml
```

세 파일의 project/region/cluster 이름을 맞춥니다. Bootstrap tfvars의 `bastion_image_build_operators`에 실제 제작 운영자 user/group을, DR tfvars의 `operator_members`에 Bastion/GKE 운영자를 넣습니다. 두 권한은 서로 다릅니다. DR tfvars의 `bastion_image`에는 [준비한 고정 이미지](bastion-image.md)를 넣습니다. AWS VPC·RDS·기존 GCP망과 제작망 `10.250.0.0/26`이 겹치지 않는지 먼저 확인합니다. `max_pods_per_node=32`는 노드당 한도이며 실제 수용량은 리소스 requests와 시스템 Pod까지 포함해 검증합니다.

초기에는 SQL/Redis/Filestore/VPN과 Workload Identity 바인딩이 꺼져 있습니다. 이는 foundation부터 순서대로 연결하기 위한 값입니다. **DB 복제까지 켜지 않은 상태를 Pilot Light 완료로 취급하지 않습니다.**

## 2. Bootstrap 한 번 적용하고 state를 GCS로 이전

초기 bootstrap은 아직 state 버킷이 없어 로컬 state로 실행합니다.

```powershell
terraform -chdir=gcp/00-bootstrap init
terraform -chdir=gcp/00-bootstrap plan -out=bootstrap.tfplan
terraform -chdir=gcp/00-bootstrap apply bootstrap.tfplan
terraform -chdir=gcp/00-bootstrap output
```

생성된 `state_bucket`으로 두 `backend.hcl.example`의 bucket을 수정합니다. prefix는 bootstrap=`gcp/bootstrap`, DR=`gcp/dr`로 다르게 둡니다.

```powershell
Copy-Item gcp/00-bootstrap/00-backend.tf.example gcp/00-bootstrap/00-backend.tf
Copy-Item gcp/00-bootstrap/backend.hcl.example gcp/00-bootstrap/backend.hcl
# backend.hcl의 bucket 수정 후
terraform -chdir=gcp/00-bootstrap init -migrate-state -backend-config=backend.hcl
terraform -chdir=gcp/00-bootstrap state list

Copy-Item gcp/environments/dr/00-backend.tf.example gcp/environments/dr/00-backend.tf
Copy-Item gcp/environments/dr/backend.hcl.example gcp/environments/dr/backend.hcl
# 동일 버킷, prefix=gcp/dr 확인 후
terraform -chdir=gcp/environments/dr init -backend-config=backend.hcl
```

이후 두 root 모두 GCS를 사용합니다. GCS backend의 잠금과 버킷 버전 관리가 적용됩니다. apply 횟수나 standby/active에 따라 새 state를 만들지 않습니다. 다른 작업자와 같은 root를 동시에 apply하지 않습니다. state/plan에는 복제 비밀번호·VPN PSK·Redis AUTH 값이 들어갈 수 있어 Git과 공유 메신저에 올리지 않습니다. [GCS backend](https://developer.hashicorp.com/terraform/language/backend/gcs)

### 2.1. Bastion 고정 이미지 제작

Bootstrap apply가 `emr-platform-bastion-image` 전용 VPC·subnet, builder/VM 서비스 계정, IAP SSH·egress deny 방화벽을 만듭니다. 이 VPC와 DR VPC 사이의 peering·route·VPN은 없습니다. 실제 image는 Terraform apply가 아니라 Packer 명령이 생성하며, DR state를 철거해도 유지됩니다.

```powershell
terraform -chdir=gcp/00-bootstrap output -json bastion_image_build
# 출력을 저장소 밖 build.pkrvars.hcl에 옮긴 뒤:
$build = terraform -chdir=gcp/00-bootstrap output -json bastion_image_build | ConvertFrom-Json
$env:CLOUDSDK_AUTH_IMPERSONATE_SERVICE_ACCOUNT = $build.builder_service_account
packer init gcp/image-build/bastion.pkr.hcl
packer validate -var-file=C:\secure\build.pkrvars.hcl gcp/image-build/bastion.pkr.hcl
packer build -var-file=C:\secure\build.pkrvars.hcl gcp/image-build/bastion.pkr.hcl
```

기반 image·offline bundle·manifest 작성, 해시 검증, 임시 리소스 cleanup, 새 image 부팅 검사는 [Bastion 이미지 준비](bastion-image.md)를 따릅니다. 검증한 `projects/PROJECT/global/images/NAME`을 DR tfvars의 `bastion_image`에 넣은 뒤 foundation plan을 진행합니다.

## 3. DR foundation과 선택 데이터 서비스

```powershell
terraform -chdir=gcp/environments/dr plan -out=foundation.tfplan
terraform -chdir=gcp/environments/dr apply foundation.tfplan
```

VPC에는 기본 인터넷 경로·NAT·VM 공인 IP가 없습니다. `199.36.153.8/30` 전용 경로와 Private DNS로 Google API/Artifact Registry에 접속합니다. 이 경로의 next hop 이름은 `default-internet-gateway`지만, 해당 VIP 트래픽은 Google 네트워크를 사용하며 일반 인터넷 목적지를 허용하지 않습니다. IAP와 global Application Load Balancer의 반환 트래픽은 Google의 별도 라우팅 경로를 사용합니다. [Private Google Access](https://docs.cloud.google.com/vpc/docs/configure-private-google-access), [서비스별 특수 경로](https://docs.cloud.google.com/vpc/docs/routes#special-routing-paths)

운영 DR은 `sql_enabled=true`, `sql_create_database=false`로 **사용자 DB가 없는 Cloud SQL destination**을 만듭니다. `redis_enabled`, `filestore_enabled`는 활성화 준비 시 검토한 서비스만 켭니다. 기존 PoC DB에 사용자 스키마가 있으면 DMS destination으로 재사용하지 않고 백업·정리 또는 새 대상 계획을 먼저 검토합니다.

| 입력 | 실제 DR 준비 시 결정 |
| --- | --- |
| `sql_enabled`, `sql_create_database=false` | 빈 Cloud SQL DMS destination. Private IP·삭제 보호. PREPARED/PROMOTED에서는 자동 백업, 모든 단계에서 binlog 유지 |
| `dms_enabled`, `external_source` | VPN으로 도달하는 RDS private IPv4·계정·CA와 DMS profile/job |
| `replication_password` | 민감 환경 변수. Git에 저장하지 않으며 암호화된 GCS state 접근도 제한 |
| `dms_connectivity_verified`, `dms_lifecycle_phase` | 준비 전 false/PREPARED, 복제 중 true/REPLICATING, 승격 뒤 true/PROMOTED |
| `sql_availability_type`, `secondary_zone` | REGIONAL HA 및 별도 보조 존. 기존 PoC를 유지하면 ZONAL을 명시 |
| `redis_enabled`, `redis_tier`, `redis_tls_enabled` | STANDARD_HA와 TLS+AUTH. 앱 연결 설정과 CA 준비 |
| `filestore_enabled`, `filestore_tier` | REGIONAL 공유 파일. 서울 기본 용량 1TiB와 상시 비용 고려 |

데이터 리소스와 PSA/state 버킷에는 삭제 보호를 둡니다. 정리할 때 설정에서 false로 바꾸는 것만으로 삭제되지 않을 수 있습니다. 이는 DR 준비 데이터가 실수로 없어지는 것을 방지하기 위한 설정입니다.

기존 PoC의 BASIC/ZONAL 값을 새 기본값으로 덮어쓰기 전에 [HA 이관 주의점](aws-intent-and-dr-readiness.md)을 확인합니다. 특히 Filestore tier/location과 PV의 CSI source 변경은 파일 복사 및 새 PV/PVC 준비가 필요할 수 있습니다. 삭제 보호를 해제해 plan을 강제로 통과시키지 않습니다.

## 4. VPN과 RDS → Cloud SQL 복제 준비

GCP HA VPN을 먼저 만들고 출력된 2개 인터페이스 IP를 AWS 측 VPN 설정에 전달합니다.

1. `vpn_enabled=true`, `aws_cidrs`에 복제 원본이 속한 AWS 사설 대역을 지정하고 tunnels/peer_interfaces는 빈 상태로 plan/apply합니다.
2. `terraform ... output vpn`의 GCP gateway IP를 기준으로 AWS Customer Gateway, Site-to-Site VPN 및 라우팅을 준비합니다. AWS 측은 기존 AWS state/담당 절차에서 관리하며 이 GCP root가 변경하지 않습니다.
3. AWS에서 받은 외부 터널 IP·BGP IP/ASN·PSK를 DR 예제의 `peer_interfaces`, `tunnels`, `shared_secrets`에 넣습니다. 2개 또는 4개 터널을 지원하며 GCP의 두 gateway interface를 사용해야 합니다. PSK 파일은 Git에서 제외합니다.
4. 두 방향 BGP 경로와 방화벽을 확인합니다. GCP는 명시한 AWS 대역만 가져오며 기본 경로를 가져오지 않습니다. Cloud SQL의 PSA 대역도 AWS에 광고하고 Service Networking peering의 custom route 교환을 사용합니다. AWS RDS SG/라우팅도 이 연결을 허용해야 합니다.
5. RDS MySQL 8.4, ROW binlog·보존 시간, DMS 전용 계정 권한, TLS CA를 확인합니다. RDS endpoint의 private IP가 바뀌면 DMS source profile과 경로 증거를 다시 검토합니다.
6. `dms_enabled=true`, `dms_lifecycle_phase="PREPARED"`로 빈 destination과 `NOT_STARTED` profile/job을 만듭니다. BGP route, RDS SG, destination empty 여부를 확인합니다.
7. `gcloud database-migration migration-jobs demote-destination`을 실행하고 비동기 작업이 완료될 때까지 기다립니다. Cloud SQL이 `READ_REPLICA_INSTANCE`이고 자동 백업이 꺼졌는지 확인한 뒤 DMS `verify`를 실행합니다. 이 전환은 DMS가 수행하는 정상 변경이며, 복제본에는 자동 백업을 켤 수 없습니다.
8. `gcp/deployment/dr/dms-replicating.tfvars.example`을 겹쳐 새 plan을 만듭니다. 이 overlay는 `dms_lifecycle_phase="REPLICATING"`을 선언해 Terraform도 복제본의 백업 상태를 동일하게 인식하고, DMS job만 `NOT_STARTED`에서 `RUNNING`으로 바꿉니다.

```powershell
gcloud database-migration migration-jobs demote-destination `
  emr-platform-dr-continuous `
  --project=PROJECT_ID `
  --region=asia-northeast3

gcloud database-migration operations describe OPERATION_ID `
  --project=PROJECT_ID `
  --region=asia-northeast3

gcloud sql instances describe emr-platform-dr-mysql `
  --project=PROJECT_ID `
  --format="yaml(instanceType,masterInstanceName,state,settings.backupConfiguration)"

gcloud database-migration migration-jobs verify `
  emr-platform-dr-continuous `
  --project=PROJECT_ID `
  --region=asia-northeast3
```

`demoteDestination` operation의 `done: true`를 확인하기 전에는 verify와 plan으로 넘어가지 않습니다. SQL 출력은 `READ_REPLICA_INSTANCE`, `RUNNABLE`, 자동 백업 false여야 합니다.

```powershell
terraform -chdir=gcp/environments/dr plan `
  -var-file=terraform.tfvars `
  -var-file=../../deployment/dr/dms-replicating.tfvars.example `
  -out=pilot-dms-running.tfplan

$planJson = terraform -chdir=gcp/environments/dr show -json pilot-dms-running.tfplan
$planJson | python -X utf8 gcp/environments/dr/tests/check_plan_policy.py --dms-start-plan -
$planJson = $null
```

검사는 `PASS: DMS start plan changes only ... from NOT_STARTED to RUNNING.`이어야 합니다. Cloud SQL·VPN을 포함한 다른 변경, replace 또는 destroy가 하나라도 있으면 apply하지 않습니다. plan 파일은 비밀번호를 포함할 수 있으므로 저장소 밖에서 보호하고 Git에 추가하지 않습니다.

```powershell
terraform -chdir=gcp/environments/dr apply pilot-dms-running.tfplan
```

9. 초기 적재·CDC 상태, 지연, 최근 적용 시각과 합성 행 일치를 확인합니다. `REPLICATING` 중에는 이 overlay를 빠뜨린 일반 plan/apply를 실행하지 않습니다. `ignore_changes`, `-target`, `-refresh=false`, state 수동 수정으로 차이를 숨기지 않습니다.

DB 트래픽은 **VPN + PSA**로 연결합니다. 이 구현에서 Cloud SQL용 PSC endpoint를 중복 생성하지 않습니다. DB 복제에는 Redis 세션, EFS/PDF 파일, S3 객체가 포함되지 않습니다. 파일은 별도 GCS/Filestore 복사·검증 및 RPO를 정해야 합니다.

[오프라인 복제 준비 도구](replication-preparation.md)는 미리 확보한 설정 증거를 검사하고 검토할 API 요청 파일만 만듭니다. 클라우드 호출·DB 접속·초기 적재·복제 지연 PoC를 수행하지 않습니다.

공식 절차: [외부 MySQL 복제](https://docs.cloud.google.com/sql/docs/mysql/replication/configure-replication-from-external), [dump를 이용한 초기 적재](https://docs.cloud.google.com/sql/docs/mysql/replication/dump-file-replication-from-external), [HA VPN과 AWS](https://docs.cloud.google.com/network-connectivity/docs/vpn/how-to/creating-ha-vpn2).

## 5. Pilot Light 완료 기준

평상시에는 실제 프로젝트 값과 `pilot-light.tfvars.example`, `dms-replicating.tfvars.example`을 같은 `gcp/dr` state에 겹쳐 적용합니다. 복제 중인 환경에서 `dms-replicating` overlay를 빼면 Terraform이 primary 백업 설정을 복원하려 하므로 반드시 함께 사용합니다.

```powershell
terraform -chdir=gcp/environments/dr plan `
  -var-file=terraform.tfvars `
  -var-file=../../deployment/dr/pilot-light.tfvars.example `
  -var-file=../../deployment/dr/dms-replicating.tfvars.example `
  -out=pilot-light.tfplan
terraform -chdir=gcp/environments/dr apply pilot-light.tfplan
```

완료 상태는 다음과 같습니다.

- 유지: VPC/PGA/PSA, HA VPN·Cloud Router·BGP, Cloud SQL destination, DMS 초기 적재·CDC, GCS state/tools, Artifact Registry, Secret Manager와 파일 복구 자산.
- 없음: Bastion VM, GKE control plane·node pool, Redis, Filestore, Developer Connect/Git proxy 런타임, 글로벌 IP·인증서·Cloud Armor, Gateway·앱 Pod.
- 확인: DMS 지연과 마지막 적용 시각, 합성 row 일치, VPN 양쪽 터널/BGP, 이미지·차트 digest, 파일 백업 checksum, quota.

`terraform plan`에 Bastion/GKE/edge가 나타나지 않아야 합니다. GKE는 Terraform 리소스가 아니므로 콘솔에 남아 있다면 state 문제가 아니라 이전 리허설의 클러스터입니다. 업무 트래픽과 데이터 보존을 확인한 뒤 `cluster.py delete`로 정리합니다.

## 6. 수동 failover — 데이터 승격과 활성화 1차 apply

1. 외부 장애 증거·영향·복제 마지막 성공 시각·미복제 범위를 기록하고 담당자가 DR을 선언합니다.
2. AWS writer가 다시 살아날 가능성까지 고려해 쓰기를 차단합니다. Route 53이 살아 있다는 사실은 writer 차단 증거가 아닙니다.
3. 최신 DMS 위치와 RPO를 확인한 뒤 운영자가 migration job을 승격합니다. 승격은 단방향이며 Terraform이나 `cluster.py`가 대신하지 않습니다. Cloud SQL의 `instanceType`이 primary이고 `masterInstanceName`이 비어 있으며 쓰기가 가능한지 확인합니다.
4. `dms-promoted.tfvars.example`로 별도 조정 plan을 만들고 정책 검사를 통과시킵니다. DMS 승격이 PITR를 이미 활성화했다면 no-op이고, 그렇지 않으면 Cloud SQL 자동 백업 `false → true` 한 건만 허용합니다. DMS job을 `NOT_STARTED`로 되돌리지 않습니다.

```powershell
gcloud database-migration migration-jobs promote `
  emr-platform-dr-continuous `
  --project=PROJECT_ID `
  --region=asia-northeast3

gcloud database-migration migration-jobs describe `
  emr-platform-dr-continuous `
  --project=PROJECT_ID `
  --region=asia-northeast3 `
  --format="yaml(state,phase,error)"

gcloud sql instances describe emr-platform-dr-mysql `
  --project=PROJECT_ID `
  --format="yaml(instanceType,masterInstanceName,state,settings.backupConfiguration)"

terraform -chdir=gcp/environments/dr plan `
  -var-file=terraform.tfvars `
  -var-file=../../deployment/dr/pilot-light.tfvars.example `
  -var-file=../../deployment/dr/dms-promoted.tfvars.example `
  -out=promotion-reconcile.tfplan

$planJson = terraform -chdir=gcp/environments/dr show -json promotion-reconcile.tfplan
$planJson | python -X utf8 gcp/environments/dr/tests/check_plan_policy.py --dms-promotion-plan -
$planJson = $null
terraform -chdir=gcp/environments/dr apply promotion-reconcile.tfplan
```

검사는 `PASS: promotion plan declares primary/RUNNING and changes no resources.` 또는 `PASS: promotion plan restores backups only on ...`이어야 합니다. 다른 변경이 있으면 적용하지 않습니다. [DMS 승격 동작](https://docs.cloud.google.com/database-migration/docs/mysql/promote-migration)

5. activation overlay를 검토하고 1차 apply 합니다. activation은 `dms_lifecycle_phase="PROMOTED"`를 유지하면서 Bastion, Redis/Filestore, Git 연결 기반, 글로벌 edge 준비를 만들지만 아직 Workload Identity 바인딩은 만들지 않습니다.

```powershell
terraform -chdir=gcp/environments/dr plan `
  -var-file=terraform.tfvars `
  -var-file=../../deployment/dr/activation.tfvars.example `
  -out=activation-1.tfplan
terraform -chdir=gcp/environments/dr apply activation-1.tfplan
```

Cloud SQL·VPN·DMS에 replace/destroy가 있거나 Cloud SQL 백업 복원 외의 수정이 다시 나타나면 apply하지 않습니다. `activation.tfvars.example`의 `service_domain`, Redis/Filestore 선택, 운영 값은 실제 입력으로 검토합니다.

## 7. Terraform 출력 전달과 Bastion에서 GKE 생성

로컬 PowerShell:

```powershell
New-Item -ItemType Directory -Force gcp/build | Out-Null
terraform -chdir=gcp/environments/dr output -json | Out-File gcp/build/terraform-output.json -Encoding utf8
python gcp/scripts/handoff.py --terraform-output gcp/build/terraform-output.json --deployment gcp/gke/cluster-dr.local.yaml --output gcp/build/cluster-dr.yaml
$drConfig = python -c "import json,yaml; print(json.dumps(yaml.safe_load(open('gcp/build/cluster-dr.yaml', encoding='utf-8'))))" | ConvertFrom-Json
$drBastion = $drConfig.infrastructure.bastion.name
$drZone = $drConfig.infrastructure.bastion.zone
tar --exclude=__pycache__ -czf gcp/build/dr-operations.tgz -C gcp scripts -C build cluster-dr.yaml
gcloud compute scp gcp/build/dr-operations.tgz "${drBastion}:~/dr-operations.tgz" --project=$drProject --zone=$drZone --tunnel-through-iap
gcloud compute ssh $drBastion --project=$drProject --zone=$drZone --tunnel-through-iap
```

`handoff.py`는 허용한 비민감 필드만 전달합니다. state·비밀번호·전체 Terraform 출력은 Bastion으로 복사하지 않습니다. 생성 전에 리전 제공 버전을 조회해 `cluster.provisioning.version`을 지정합니다.

Bastion Linux:

```sh
mkdir -p ~/dr-operations
tar -xzf ~/dr-operations.tgz -C ~/dr-operations
cd ~/dr-operations
export DR_PROJECT=PROJECT_ID
python3 scripts/cluster.py create --config cluster-dr.yaml
python3 scripts/cluster.py create --config cluster-dr.yaml --execute --confirm-project "$DR_PROJECT"
python3 scripts/cluster.py credentials --config cluster-dr.yaml --kubeconfig "$PWD/dr.kubeconfig" --execute --confirm-project "$DR_PROJECT"
export KUBECONFIG="$PWD/dr.kubeconfig"
python3 scripts/smoke.py --mode platform --config cluster-dr.yaml --kubeconfig "$KUBECONFIG" --execute --confirm-project "$DR_PROJECT"
```

기본 regional cluster는 세 존에 각각 1개, 총 3개 노드입니다. 같은 이름이 있으면 설정을 검증해 일치할 때만 재사용합니다.

## 8. Workload Identity 2차 apply와 GitOps 배포

GKE의 workload pool이 생긴 뒤 activation 입력에서 `enable_workload_identity_bindings=true`로 바꾸고 같은 `gcp/dr` state에 다시 plan/apply합니다. KSA 이름은 실제 GitOps values와 맞춰야 합니다.

그다음 [사설 GitOps 런북](gitops-pilot-light.md)에 따라 Artifact Registry에서 ESO와 Argo CD를 bootstrap하고, Developer Connect Git proxy와 OCI 인증을 연결합니다. `appEnabled=false`로 플랫폼을 먼저 검증한 뒤, Cloud SQL이 유일한 writer임을 재확인하고 activation values를 사람이 검토·병합합니다.

```sh
python3 scripts/smoke.py --mode active --config cluster-dr.yaml --kubeconfig "$KUBECONFIG" --execute --confirm-project "$DR_PROJECT"
```

SecretStore/ESO, Gateway/HTTPRoute, backend health, DB 쓰기, 파일, 로그인·환자 조회·접수·진료 저장·진료 완료·수기 진단서 PDF를 확인합니다. AI 기능은 DR 제한 응답이어야 하며 핵심 업무를 막지 않아야 합니다. 검증 뒤에만 Route 53을 GCP 글로벌 주소로 수동 전환합니다.

## 9. 수동 failback과 엄격한 Pilot Light 복귀

1. AWS를 복구하되 DNS부터 되돌리지 않습니다. GCP가 현재 유일한 writer입니다.
2. GCP → AWS 역방향 이관 또는 검증된 export/import와 파일 증분 복사를 수행합니다.
3. GCP의 신규 쓰기를 중지하고 최종 delta, 관계 무결성, 표본 checksum, PDF/파일을 검증합니다.
4. AWS에서 실제 핵심 업무를 확인한 뒤 Route 53을 수동 복귀하고 잔여 요청을 확인합니다.
5. GitOps에서 `appEnabled=false`를 반영하고 GCP에 업무 트래픽과 새 쓰기가 없음을 확인합니다.
6. Bastion에서 GKE를 삭제합니다. 두 확인 플래그는 failback 완료와 무트래픽을 각각 증명합니다.

```sh
python3 scripts/cluster.py delete --config cluster-dr.yaml
python3 scripts/cluster.py delete --config cluster-dr.yaml --execute \
  --confirm-project "$DR_PROJECT" \
  --confirm-no-production-traffic \
  --confirm-failback-complete
```

7. 로컬에서 Pilot Light overlay로 plan/apply하여 Bastion·Redis·Filestore·GitOps 기반·edge 리소스를 제거합니다. 이때 기존 승격 DB를 보존하는 동안에는 `dms_lifecycle_phase="PROMOTED"`를 유지합니다. Cloud SQL·VPN·DMS·복구 자산의 삭제나 교체가 보이면 적용하지 않습니다.
8. 승격했던 Cloud SQL과 완료된 DMS job은 입력을 `PREPARED`로 바꾼다고 자동으로 새 replica/job이 되지 않습니다. 다음 DR은 새 destination과 migration job을 재시드한 뒤에만 `PREPARED → REPLICATING` 수명주기를 다시 시작합니다.

`standby` 명령은 리허설 중 일시적으로 노드를 0으로 낮추는 보조 기능으로만 남깁니다. 정상 failback의 최종 상태는 GKE control plane까지 없는 strict Pilot Light입니다.

## 검증 범위

- 자동: HCL fmt/validate, mock plan 계약/거부 테스트, Python handoff·잘못된 대상 차단·node capacity·read-only smoke 테스트.
- 실제 계정 필요: API 권한/서비스 제한, 이미지 도구 버전, GKE 생성, quota, IAP/PSA/VPN 도달성, 복제·TLS·ESO·Helm 배포 및 업무 PoC.
- 별도 운영 작업: AWS VPN peer 설정, 호환 앱 이미지·OCI 게시 및 CI 연계, 선언한 Gateway/TLS/Cloud Armor의 실접속 검증, 파일 동기화, DB 초기 적재/승격/역방향 복제, DNS 전환.

이 브랜치의 스크립트에는 Terraform apply나 DB 승격/DNS 전환을 묶어 실행하는 명령이 없습니다. 적용은 각 단계의 plan과 실제 상태를 확인하며 진행합니다.
