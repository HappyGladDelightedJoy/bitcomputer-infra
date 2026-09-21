# GCP DR 구축·운영 런북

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

`sql_enabled`, `redis_enabled`, `filestore_enabled`는 검토한 서비스만 켭니다. 실제 AWS 복제를 할 SQL은 **빈 standalone DB를 먼저 만들지 않고**, VPN과 복제 입력이 준비됐을 때 `sql_role="replica"`와 `external_source`를 함께 설정합니다. standalone primary는 독립 테스트용 선택지입니다. 이미 primary로 만든 DB를 replica로 변경하는 것은 무중단 토글이 아니며 별도의 이관 설계가 필요합니다.

| 입력 | 실제 DR 준비 시 결정 |
| --- | --- |
| `sql_enabled`, `sql_role`, `external_source` | 외부 복제 replica 생성. 원본 private IPv4·엔진·계정·TLS/초기 적재 방식 |
| `replication_password` | 민감 tfvars 또는 안전한 환경 변수. Git에 저장하지 않음 |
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
5. RDS의 ROW binlog·보존 시간·복제 계정 권한·버전 호환·초기 적재 방법을 확인합니다. GTID 조건은 적재 방식에 따라 다릅니다. RDS endpoint의 IP가 바뀌면 source representation 갱신 절차가 필요합니다. DNS를 한 번 조회한 IP가 영구 고정이라고 가정하지 않습니다. Cloud SQL 외부 복제는 DB 사용자 계정을 복사하지 않으므로 대상 root 비밀번호·앱 DB 계정을 별도로 준비하고 앱 secret과 맞춥니다.
6. source representation과 Cloud SQL replica 생성 후 `verifyExternalSyncSettings`의 오류·경고를 확인하고, 선택한 적재 방식의 준비를 마친 뒤 `startExternalSync`로 초기 적재·연속 복제를 시작합니다. managed import에서는 이 시작 요청이 원본의 초기 적재도 수행합니다. dump 방식은 일관된 dump·복제 위치와 GCS 파일을 먼저 준비합니다. Terraform은 초기 적재나 복제 시작을 대신하지 않습니다. dump를 사용하는 경우 Cloud SQL 서비스 계정에 해당 GCS 버킷의 읽기 권한도 별도로 준비합니다.
7. replication 상태·지연·최근 적용 시각과 테스트 행의 실제 일치를 확인합니다. 생성 성공이나 VPN 연결 성공만으로 복제 성공을 판정하지 않습니다.

DB 트래픽은 **VPN + PSA**로 연결합니다. 이 구현에서 Cloud SQL용 PSC endpoint를 중복 생성하지 않습니다. DB 복제에는 Redis 세션, EFS/PDF 파일, S3 객체가 포함되지 않습니다. 파일은 별도 GCS/Filestore 복사·검증 및 RPO를 정해야 합니다.

[오프라인 복제 준비 도구](replication-preparation.md)는 미리 확보한 설정 증거를 검사하고 검토할 API 요청 파일만 만듭니다. 클라우드 호출·DB 접속·초기 적재·복제 지연 PoC를 수행하지 않습니다.

공식 절차: [외부 MySQL 복제](https://docs.cloud.google.com/sql/docs/mysql/replication/configure-replication-from-external), [dump를 이용한 초기 적재](https://docs.cloud.google.com/sql/docs/mysql/replication/dump-file-replication-from-external), [HA VPN과 AWS](https://docs.cloud.google.com/network-connectivity/docs/vpn/how-to/creating-ha-vpn2).

## 5. Terraform 출력 → Bastion 설정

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

`handoff.py`는 허용한 비민감 필드만 복사하며 기존 출력 파일을 덮어쓰지 않습니다. 재생성 때 이전 파일을 다른 이름으로 보관하거나 새 출력 이름을 지정합니다. Terraform 원본 출력/state 대신 **cluster-dr.yaml과 스크립트만** Bastion으로 전달합니다. IAP는 공인 VM IP 없이 IAM·OS Login을 사용하고, 방화벽은 IAP 대역의 Bastion TCP22만 허용합니다. [IAP 접속](https://docs.cloud.google.com/iap/docs/using-tcp-forwarding)

## 6. Bastion에서 GKE 생성

생성 전에 [클러스터 YAML 안내](../gke/README.md)에 따라 리전의 제공 버전을 조회하고
로컬 YAML의 `cluster.provisioning.version`을 지정한 뒤 handoff를 다시 생성합니다.
미지정 상태에서는 새 클러스터를 실제 생성하지 않습니다.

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

첫 create는 명령만 표시합니다. 실제 create도 같은 이름의 클러스터가 있으면 private endpoint·network·range·SA·Bastion 허용 IP 등을 확인해 재사용하며, 오류/권한 거부를 '없음'으로 간주하지 않습니다. 설정이 다른 기존 클러스터를 자동 수정하거나 중복 생성하지 않습니다. CLI가 모르는 flag 오류를 내면 검증된 이미지/CLI 버전을 갱신합니다. [GKE 생성 옵션](https://docs.cloud.google.com/sdk/gcloud/reference/container/clusters/create)

기본 regional cluster는 `a,b,c` **세 존에 각각 1개, 총 3개 노드**를 만듭니다. private IP endpoint는 지정한 Bastion /32만 허용합니다. GKE의 managed control plane과 Gateway controller는 유지되지만 별도의 관리형 Argo CD는 생성하지 않습니다.

클러스터가 생성된 뒤 로컬 DR tfvars에서 `enable_workload_identity_bindings=true`로 바꾸고 같은 DR state에 다시 plan/apply합니다. `external-secrets/external-secrets`, `bitcomputer/bitcomputer` KSA 이름을 실제 Helm values와 맞춰야 합니다. Terraform은 KSA·SecretStore·ExternalSecret YAML을 배포하지 않습니다.

## 7. OCI 산출물·시크릿·앱 연결

[서비스 배포 런북](service-deployment.md)의 로컬 Terraform 진입점 준비 → 이미지/차트 게시 → Secret/파일 준비 → Bastion ESO/prepare → 수동 승격 후 activate 순서를 사용합니다.

이 브랜치의 GCP 전용 차트는 frontend·Spring Boot, SQL Auth Proxy, ESO, Filestore PV/PVC, GKE Gateway/HTTPRoute를 연결합니다. 기존 AWS 차트의 GCP values만 사용하지 않습니다. IAM·PGA·PSA 및 사용자 요청 흐름은 [모듈·통신 비교](network-and-modules.md)를 참고하세요.

## 8. 실제 리허설 후 standby

`gke/cluster-dr.local.yaml`의 `required_deployments`를 실제 렌더된 리소스 이름에 맞추고, 파일 보존에 필요한 PVC를 `required_claims`에 넣어 handoff를 갱신합니다. 기본 목록은 예제입니다.

```sh
python3 scripts/smoke.py --mode active --config cluster-dr.yaml --kubeconfig "$KUBECONFIG" --execute --confirm-project "$DR_PROJECT"
```

이 검사는 존별 Ready 노드, 대상 Deployment rollout, 필수 PVC Bound만 확인합니다. 다음 수동 PoC까지 확인해야 합니다.

1. VPN과 실제 binlog 복제, 정한 RPO 이내 지연과 test 데이터 일치.
2. AWS 연결을 업무가 의존하지 않는 조건에서 GCP 로그인·환자 조회·접수·진료 저장·진료 완료·수기 진단서 PDF 저장/재조회.
3. AI 기능 요청에 DR 제한 안내가 나오고 MQ/AI endpoint 장애가 핵심 업무를 막지 않음. 버튼을 모두 숨기는 변경은 아님.
4. 테스트 전용 DB/복제본으로 승격·역방향 이관·failback을 리허설. 운영 replica를 리허설 때문에 무조건 승격하지 않음.
5. 데이터/파일을 보존한 채 노드 0 → 활성화를 반복하고 실제 복구 소요 시간을 측정.

사용자 트래픽이 없고 시험 쓰기가 정리된 것을 확인한 후:

```sh
python3 scripts/cluster.py standby --config cluster-dr.yaml
python3 scripts/cluster.py standby --config cluster-dr.yaml --execute --confirm-project "$DR_PROJECT" --confirm-no-production-traffic
python3 scripts/smoke.py --mode standby --config cluster-dr.yaml --kubeconfig "$KUBECONFIG" --execute --confirm-project "$DR_PROJECT"
```

standby는 autoscaling을 먼저 끄고 **모든 지정 존의 default-pool을 0**으로 줄입니다. 다른 node pool이나 cluster-level node auto-provisioning(NAP)이 있으면 중단합니다. 삭제 전 drain 과정에서 PDB·볼륨·종료 지연이 생길 수 있으므로 완료 상태를 확인합니다. 노드가 없으면 앱과 노드 위 ESO/Collector Pod도 실행되지 않습니다. Cloud SQL 복제와 관리형 서비스는 노드 없이 계속 유지됩니다.

## 9. 수동 failover

1. 외부 장애 증거·영향·복제 마지막 성공 시각·미복제 데이터 범위를 기록하고 담당자가 DR을 결정합니다. Route 53이 정상이어도 AWS가 쓰기를 다시 시작할 가능성을 고려해 기존 writer를 차단합니다.
2. 최신 복제 위치를 확인하고 **운영자가 Cloud SQL replica를 승격**합니다. 승격은 `cluster.py activate`나 Terraform이 수행하지 않습니다. 마지막 복제 이후 데이터 손실 가능성을 판단해야 합니다.
3. 승격 성공 후 DR tfvars의 `sql_role`을 `primary`로 바꿉니다. `external_source`와 source representation은 그대로 유지합니다. 로컬에서 refresh-only plan을 검토·반영하고, 일반 plan에서 DB 재생성/원본 연결 재설정이 없는지 확인한 뒤 primary의 백업 설정만 필요한 범위로 반영합니다.
4. 노드를 활성화합니다.

   ```sh
   python3 scripts/cluster.py activate --config cluster-dr.yaml --execute --confirm-project "$DR_PROJECT"
   python3 scripts/smoke.py --mode platform --config cluster-dr.yaml --kubeconfig "$KUBECONFIG" --execute --confirm-project "$DR_PROJECT"
   ```

5. 갱신한 output으로 서비스 런북의 `service.py activate`와 `smoke.py --mode active`를 실행하고 SecretStore/ESO, DB 쓰기, 파일, HTTPS 인증서와 실제 핵심 업무를 확인합니다. GKE 생성·노드 증설에 필요한 quota가 확보되어 있어야 합니다.
6. GCP 진입점으로 Route 53을 **수동 전환**하고 DNS 캐시/TTL이 남는 동안 두 클라우드에 쓰기가 나뉘지 않게 합니다. 전환 시각·최종 DB 위치·검증 결과를 기록합니다.

SQL의 `sql_role=primary`는 수동 승격 이후 Terraform 구성을 맞추기 위한 값입니다. 승격 전에 그 값만 바꿔 apply하는 방식으로 DB를 승격하지 않습니다. GKE의 active/standby는 용량 설정일 뿐 DB 역할·DNS·사람의 DR 결정을 뜻하지 않습니다.

## 10. 수동 failback

1. AWS 복구만 확인하고 DNS부터 되돌리지 않습니다. GCP에서 새로 저장한 진료 데이터와 파일이 현재 최신 원본입니다.
2. AWS 대상 DB/스토리지를 준비하고 GCP → AWS 역방향 복제 또는 검증된 export/import를 수행합니다. 현재 RDS → Cloud SQL 설정이 자동으로 반대로 작동하지 않습니다.
3. 짧은 쓰기 중단 시간을 정해 GCP의 새 쓰기를 막고, 최종 delta·행/업무별 검증·파일 참조를 맞춥니다. 양쪽 동시 쓰기를 허용하지 않습니다.
4. AWS의 로그인·접수·저장·진단서 파일을 실제로 확인한 뒤 Route 53을 수동 복귀합니다. TTL과 잔여 요청을 확인합니다.
5. GCP에 새 쓰기가 없고 AWS가 정상임을 확인한 뒤에만 standby 명령을 실행합니다. 승격했던 Cloud SQL을 다음 DR용 replica로 재구성하는 것은 별도 데이터 보존 작업입니다. `sql_role`을 replica로 되돌리는 것만으로 복제가 다시 준비되지 않습니다.

## 검증 범위

- 자동: HCL fmt/validate, mock plan 계약/거부 테스트, Python handoff·잘못된 대상 차단·node capacity·read-only smoke 테스트.
- 실제 계정 필요: API 권한/서비스 제한, 이미지 도구 버전, GKE 생성, quota, IAP/PSA/VPN 도달성, 복제·TLS·ESO·Helm 배포 및 업무 PoC.
- 별도 운영 작업: AWS VPN peer 설정, 호환 앱 이미지·OCI 게시 및 CI 연계, 선언한 Gateway/TLS/Cloud Armor의 실접속 검증, 파일 동기화, DB 초기 적재/승격/역방향 복제, DNS 전환.

이 브랜치의 스크립트에는 Terraform apply나 DB 승격/DNS 전환을 묶어 실행하는 명령이 없습니다. 적용은 각 단계의 plan과 실제 상태를 확인하며 진행합니다.
