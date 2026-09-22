# Bastion 운영 권한, WAF, Filestore 백업

이 문서는 적용 전 검토와 운영 절차를 설명한다. 코드 변경만으로 IAM/WAF가 배포되거나 백업이 생성되지 않는다. AWS 리소스, NAT, 관측성 설정은 추가하지 않는다.

## Bastion: 생성 후 운영 프로필로 전환

`bastion_iam_profile = "create"`가 기본값이다. 기존 서비스 계정과 IAM 리소스 주소/역할을 유지하며 `roles/container.admin`으로 클러스터를 생성할 수 있다. 클러스터 생성과 초기 GitOps 준비 후 `"operations"`로 전환하면 이 역할을 제거하고 다음 프로젝트 custom role만 추가한다.

| 권한 | 사용 목적 |
| --- | --- |
| `container.clusters.get`, `container.clusters.list` | 기존 클러스터 조회 |
| `container.clusters.getCredentials`, `container.clusters.connect` | kubeconfig 획득 및 연결 |
| `container.clusters.update` | 기존 노드 풀 크기 변경 등 클러스터 운영 |
| `container.operations.get`, `container.operations.list` | 장기 작업 결과 확인 |

`clusters.create/delete`는 제외한다. 기존 Compute 조회, API 사용, 로그/메트릭 기록, 저장소 읽기, node SA에 한정된 `actAs`는 유지한다. 단, `clusters.update`는 resize만을 위한 권한이 아니며 프로젝트의 다른 클러스터 변경에도 사용될 수 있다. 이 구성은 생성/삭제 권한 축소이며 완전한 최소 권한 구현은 아니다. Terraform을 실행하는 별도 관리 주체는 custom role 생성 및 IAM 변경 권한이 필요하다.

GCP IAM과 Kubernetes RBAC는 별도다. Argo CD/CRD/ClusterRole 설치를 계속하려면 **전환 전에** 클러스터 관리자 자격으로 Bastion SA의 Kubernetes 권한을 준비해야 한다. 이 저장소의 클러스터 전체 GitOps 설치를 사용하는 경우 다음은 명시적인 광범위 RBAC 예시다. 이메일은 실제 handoff의 Bastion 서비스 계정으로 치환한다.

```bash
kubectl create clusterrolebinding dr-bastion-gitops-admin \
  --clusterrole=cluster-admin \
  --user=emr-platform-dr-bastion@PROJECT_ID.iam.gserviceaccount.com
```

이 binding은 Kubernetes 내 관리자 권한을 남긴다. 설치 이후 더 작은 역할로 교체하려면 사용하는 chart/CRD와 운영 명령을 기준으로 별도 RBAC를 설계해야 한다. 기존 관리자의 비상 접근을 보존한 상태에서 다음을 확인하고 `bastion_iam_profile = "operations"` 계획을 검토/적용한다.

1. 현재 관리 자격으로 `kubectl auth can-i --as=BASTION_SA_EMAIL create clusterrolebindings.rbac.authorization.k8s.io`를 확인한다.
2. 전환 후 실제 Bastion 자격으로 기존 `cluster.py` credentials/describe 명령, `kubectl auth can-i create customresourcedefinitions.apiextensions.k8s.io`, `kubectl auth can-i create deployments -n argocd`를 확인한다. 실제 명령 이름/인수는 `cluster.py --help`를 따른다.
3. 승인된 연습에서 기존 노드 풀 resize, GitOps 설치/업그레이드와 상태 확인을 검증한다. 로컬 mock 테스트는 실제 IAM 승인이나 클러스터 RBAC 동작을 증명하지 않는다.
4. IAM Policy Troubleshooter 또는 권한 테스트로 `container.clusters.create/delete`가 다른 상속 역할에서 허용되지 않는지 확인한다. 실패를 확인하려고 실제 클러스터 삭제를 실행하지 않는다.

근거: [GKE API 권한](https://docs.cloud.google.com/kubernetes-engine/docs/reference/api-permissions), [GKE IAM 역할/권한](https://docs.cloud.google.com/iam/docs/roles-permissions/container).

## Cloud Armor SQLi/XSS

`service_domain`이 있을 때 기존 edge 정책에 `sqli-v33-stable`(priority 100), `xss-v33-stable`(200)을 추가한다. 기존 IP throttle(1000)보다 먼저 평가한다. `waf_preview = true`, `waf_sensitivity = 1`이 기본값이다. preview는 탐지 결과를 검토하는 단계이며 해당 WAF 규칙으로 요청을 차단하지 않는다. enforcement 전환은 `waf_preview = false`이며 매칭 시 `deny(403)`이다. sensitivity는 1~4를 지원하며 실제 적용되는 시그니처는 각 ruleset에 따른다.

정책 생성만으로 애플리케이션이 보호되지 않는다. 기존 GKE Gateway의 `GCPBackendPolicy`가 이 정책을 실제 backend에 연결했는지 먼저 확인한다. 테스트용 승인 도메인에서 정상 URL, 로그인, 검색, 파일 업로드를 실행한 뒤 다음과 같은 합성 요청으로 매칭을 확인한다.

```bash
curl -i --get 'https://TEST_DOMAIN/search' --data-urlencode "q=1' OR '1'='1' --"
curl -i --get 'https://TEST_DOMAIN/search' --data-urlencode 'q=<script>alert(1)</script>'
```

preview에서는 응답 코드만으로 탐지를 판단하지 않는다. 현재 사용할 수 있는 backend 요청 로그의 `previewSecurityPolicy` 및 매칭 시그니처를 확인한다. 이 변경은 로그 수집이나 경보 리소스를 추가하지 않는다. 로그가 없다면 preview 검증을 완료했다고 간주하지 않는다. 정상 요청의 오탐을 검토한 뒤 enforcement 계획을 적용하고, 동일 공격 요청의 WAF 403과 정상 요청의 원래 응답을 함께 검증한다. 애플리케이션 자체 403과 WAF 403도 구분한다. 필요하면 preview로 되돌려 원인을 조사한다. WAF는 모든 공격 차단이나 애플리케이션 입력 검증을 보장하지 않는다.

근거: [규칙 설정](https://docs.cloud.google.com/armor/docs/configure-waf), [SQLi/XSS 시그니처와 sensitivity](https://docs.cloud.google.com/armor/docs/waf-rules).

## Filestore: 수동 백업과 보존 검토

현재 고정된 Google provider 7.46.1 schema에서 Filestore instance에 예약 백업 policy 블록은 없다. 별도 `google_backup_dr_backup_plan_association`은 `file.googleapis.com/Instance`를 지원하므로 native backup plan/vault/association 구성은 향후 선택지다. 다만 공식 문서상 Filestore enhanced backups는 Restricted GA로 계정 접근 승인이 필요하다. 계정 지원 여부와 vault/retention 요구가 아직 확인되지 않아 이 변경은 `file_backup.py` 수동 실행 도구와 보존 검토를 제공한다. **AWS의 일일 예약 백업과 자동 보존 정책에 대한 동등성은 아직 없다.** 관리형 구성을 원하면 계정 접근을 확인한 뒤 별도 plan/vault/association을 검토한다. [예약 백업 공식 문서](https://docs.cloud.google.com/filestore/docs/scheduling-backups)를 참고한다.

필수 조건은 Filestore API, gcloud, 정확한 프로젝트/instance/location/share 및 백업 실행 주체다. 기존 Bastion 프로필은 Filestore 백업 권한을 자동 부여하지 않는다. 별도 백업 주체의 custom role에 필요한 `file.instances.get`, `file.backups.create/get/list`, `file.operations.get` 및 `serviceusage.services.use`를 검토해 부여하고 실제 계정에서 검증한다. 삭제 권한은 이 도구에 필요하지 않다. [Filestore IAM 권한](https://docs.cloud.google.com/filestore/docs/iam)을 기준으로 조직의 권한/조건을 확인한다.

저장소 루트에서 아래 실행은 명령 계획만 출력하고 **API를 호출하지 않는다**. 이름/위치/공유는 실제 Terraform handoff와 instance를 대조해서 치환한다. `REGIONAL` tier의 location은 `asia-northeast3`, basic tier는 `asia-northeast3-a`와 같은 zone이다. 대상 backup region은 원본과 다른 리전으로 선택할 수도 있다.

```bash
python gcp/scripts/file_backup.py create \
  --project PROJECT_ID --instance emr-platform-dr-files \
  --location asia-northeast3 --file-share emr \
  --backup-region asia-northeast3 --backup-name files-20260921-010000
```

실제 백업이 승인되면 같은 명령에 아래 두 인수를 추가한다. 스크립트는 instance 전체 경로/READY/share, 기존 backup 이름과 해당 source의 진행 중 백업을 확인하고 생성한다. gcloud의 동기 완료를 기다린 뒤 새 backup의 전체 경로, 원본 instance/share, 소유 label, `READY`를 다시 확인해야 성공한다. 실패/timeout이면 작업을 조회하고 같은 이름으로 무조건 재시도하지 않는다.

```bash
--execute --confirm-source projects/PROJECT_ID/locations/asia-northeast3/instances/emr-platform-dr-files
```

앱 수준 정합성이 필요하면 write fence/flush와 필요 시 unmount를 별도로 완료한 뒤 백업한다. `READY`는 백업 준비 상태이며 실제 복구 검증을 대체하지 않는다. 별도 복원 인스턴스를 이용해 샘플 파일/checksum/소유권과 앱 읽기를 검증하고 결과를 보관한다. [백업 권장 사항](https://cloud.google.com/filestore/docs/backups), [gcloud 생성 명령](https://docs.cloud.google.com/sdk/gcloud/reference/filestore/backups/create)을 참고한다.

보존 검토는 조회 결과를 JSON으로 내보낸 후 로컬에서만 실행한다. 첫 명령만 읽기 API를 호출한다.

```bash
gcloud filestore backups list --project PROJECT_ID --region asia-northeast3 --format=json > backups.json
python gcp/scripts/file_backup.py retention \
  --project PROJECT_ID --instance emr-platform-dr-files \
  --location asia-northeast3 --file-share emr --backup-region asia-northeast3 \
  --inventory backups.json --keep-days 30 --keep-count 7
```

이 도구는 **삭제 API/삭제 명령을 생성하거나 실행하지 않는다**. 동일 project/backup region/source instance/share, `managed-by=gcp-dr-file-backup` label을 가진 `READY` 백업만 검토한다. 최신 keep-count개를 보존하고, keep-days 이내의 새 READY 사본이 있을 때만 그보다 오래된 사본을 수동 검토 후보로 표시한다. 다른 소유자/원본은 무시하며 자기 소유 백업이 진행 중이면 중단한다. JSON은 오래될 수 있으므로 실제 삭제를 별도 승인하기 전에 inventory와 최근 복원 증거를 다시 확인해야 한다. 미관리/과거 백업을 자동으로 채택하지 않는다.

일일 운영을 준비할 때에는 별도 실행 주체를 가진 Cloud Scheduler + 인증된 Cloud Run 작업/함수 또는 이미 승인된 운영 runner에 매일 off-peak 실행을 등록한다. 작업은 UTC 시각이 포함된 고유 이름으로 위 create 실행을 호출하고, 중복 실행을 잠그며, READY 확인 실패를 운영 실패로 처리한다. 정확한 원본 경로를 고정하고 서비스 계정 키 파일 대신 runner identity를 사용한다. 정기 retention은 위 검토 결과까지만 산출하고 삭제 자동화는 추가하지 않는다. 등록 후 적어도 두 번의 예약 실행, 중복/실패 처리, 복원 결과를 검증해야 일일 백업 운영 완료로 판단할 수 있다. 이 저장소 변경은 스케줄러/runner를 배포하지 않는다.
