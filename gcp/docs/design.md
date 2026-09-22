# GCP DR 구현 기준

사용자가 승인한 운영 방식: 로컬 Terraform, GCS state, IAP Bastion, Bastion의 gcloud로 GKE 생성·관리. AWS 파일과 배포 방식은 유지한다.

## 범위

- `gcp/00-bootstrap`: Google API 활성화, GCS state·도구 보관 버킷, Artifact Registry 이미지·미러·OCI 차트 저장소.
- `gcp/environments/dr`: 네트워크·사설 Google API 접근·PSA·GCP VPN·IAM·Cloud SQL·Redis·공유 스토리지·Bastion·앱 버킷·Secret Manager·기본 관측.
- GKE와 노드 풀은 Terraform 리소스로 만들지 않는다. 검증된 JSON을 소비하는 Python 스크립트가 gcloud를 호출한다.
- Cloud SQL 외부 복제는 명시적인 입력이 있을 때만 구성한다. 빈 독립 DB를 DR 준비 완료로 취급하지 않는다.
- DB 승격·AWS로의 역동기화·Route 53 전환은 자동 실행하지 않는다. 노드 축소에는 별도의 확인을 요구한다.
- 일반 인터넷 egress와 Cloud NAT, 공인 VM IP는 사용하지 않는다. IAP의 제한된 SSH 인바운드는 허용한다.
- `service_domain`을 설정하면 HTTPS IP·인증서·Cloud Armor를 준비하고, GCP 전용 차트가 GKE Gateway·ESO 연결·frontend/Spring Boot·Filestore PV/PVC를 배포한다. 앱은 Redis 호환 수정이 포함된 이미지를 사용한다.
- 파일·DB 복제의 실동작, 앱 배포 결과, AWS VPN 연결 반대쪽 작업은 계정에서 수행할 통합 검증 항목이다. 구현 범위와 실행 순서는 [서비스 배포 런북](service-deployment.md)을 따른다.

## 관리 경계

Terraform state는 bootstrap과 dr 두 개다. bootstrap은 로컬로 먼저 생성한 뒤 GCS로 옮긴다. GKE 설정·노드 수는 gcloud 스크립트에만 맡긴다. Google Provider와 Kubernetes/Helm Provider를 같은 root에 섞지 않는다.

## 공통 설정

- Terraform `>= 1.16.0, < 2.0.0`, Google Provider 7.x의 검증한 버전을 lock 파일로 고정한다.
- 기본 리전 `asia-northeast3`, 기본 존 `asia-northeast3-a`; 프로젝트 ID·운영자 IAM member·Bastion 이미지·AWS VPN 값은 사용자 입력이다.
- 기본 CIDR: 앱 `10.80.0.0/20`, Pod `10.84.0.0/14`, Service `10.88.0.0/20`, PSA `10.90.0.0/16`, 제어 영역 `172.20.0.0/28`. AWS 및 다른 피어와 겹치면 실행 전에 변경한다.
- Bastion은 검증된 커스텀 이미지 self-link를 받는다. 부팅 시 인터넷에서 설치하지 않는다. 도구 묶음은 별도 GCS 경로로 준비할 수 있다.
- SQL·파일·버킷에는 삭제 보호를 적용한다. Secret 값은 handoff에 포함하지 않는다. 민감한 Terraform 입력은 state에 남을 수 있으므로 GCS 접근을 제한한다.
- 업무 앱은 AI 제외, RabbitMQ·ArangoDB·Bedrock·GPU 리소스를 만들지 않는다.
- 신규 DR 데이터는 REGIONAL SQL·Filestore와 STANDARD_HA Redis를 기본으로 하되 생성 여부는 기존 enabled 입력으로 결정한다. 기존 단일 존 PoC는 명시적 override로 유지한다. HA 전환이 기존 데이터 이전을 자동 수행하지 않는다.
- 활성 앱은 HPA·PDB와 존 분산을 사용한다. regional GKE의 제어 영역 HA와 앱/데이터 HA는 따로 검증한다. [설계 의도와 이관 경계](aws-intent-and-dr-readiness.md)를 따른다.

## Terraform → 스크립트 인터페이스

root output `handoff`의 값은 다음 형식이다. 값이 없는 선택 리소스는 null이다.

```json
{
  "schema_version": 1,
  "project_id": "example-project",
  "region": "asia-northeast3",
  "cluster_name": "emr-platform-dr",
  "network": "projects/example-project/global/networks/emr-platform-dr-vpc",
  "subnetwork": "projects/example-project/regions/asia-northeast3/subnetworks/emr-platform-dr-app",
  "pod_range_name": "pods",
  "service_range_name": "services",
  "master_ipv4_cidr_block": "172.20.0.0/28",
  "node_service_account": "emr-platform-dr-node@example-project.iam.gserviceaccount.com",
  "node_network_tag": "emr-platform-dr-node",
  "bastion": {"name": "emr-platform-dr-bastion", "zone": "asia-northeast3-a", "private_ip": "10.80.0.2"},
  "artifact_registry": {"images": "asia-northeast3-docker.pkg.dev/example-project/emr-images", "mirror": "asia-northeast3-docker.pkg.dev/example-project/emr-mirror", "charts": "asia-northeast3-docker.pkg.dev/example-project/emr-charts"},
  "sql": {"instance_name": "emr-platform-dr-mysql", "connection_name": "example-project:asia-northeast3:emr-platform-dr-mysql", "private_ip": "10.90.0.2", "database_name": "bitcomputer", "role": "primary"},
  "redis": {"host": "10.90.1.2", "port": 6378},
  "filestore": {"ip_address": "10.90.2.2", "file_share": "emr"},
  "app_bucket": "example-project-emr-platform-dr-files",
  "secrets": {"app_secret_id": "emr-platform-dr-app", "eso_service_account": "emr-platform-dr-eso@example-project.iam.gserviceaccount.com"}
}
```

`handoff.py`는 Terraform JSON output을 allowlist로 읽고 cluster 설정을 만든다. 사용자 입력 파일을 덮어쓰지 않고 환경/프로젝트 불일치는 거절한다. DB 암호·Redis auth string·시크릿 버전 값은 출력하지 않는다.

## GKE 작업 경계

`cluster.py`는 `plan`, `create`, `credentials`, `activate`, `standby`, `status`, `delete`를 제공한다. 기본은 출력만 하며 변경 명령에는 `--execute --confirm-project`가 필요하다. standby와 delete에는 `--confirm-no-production-traffic`, delete에는 `--confirm-failback-complete`도 필요하다. SSH 인바운드 정책과 별개로 제어 영역의 외부 IP 접근을 비활성화한다.

regional GKE의 노드 수가 존별 수임을 설정과 화면에 표시한다. strict Pilot Light에는 클러스터가 없으며 DR 때 create한다. standby는 리허설 중 autoscaling을 끄고 0으로 줄이는 임시 기능이고, 정상 failback은 delete로 control plane까지 제거한다. 별도 node pool이나 cluster-level NAP가 있으면 standby를 중단한다. 생성 시 같은 이름의 클러스터가 있으면 무조건 수정하지 않고 배치·보안·identity를 확인한다. 조회 오류를 리소스 없음으로 취급하지 않는다.

## 검증

Python 동작 테스트, Terraform fmt/validate, mock provider plan 테스트를 실행한다. 네트워크·삭제 보호·시크릿 노출·GKE 관리 경계와 잘못된 입력 거절을 검증한다. 실제 GCP apply와 DR 복구 성공은 별도 리허설 없이는 주장하지 않는다.
