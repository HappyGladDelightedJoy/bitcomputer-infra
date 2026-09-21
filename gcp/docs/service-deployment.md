# GCP DR 핵심 서비스 배포

> 2026-09-21: 이 문서의 직접 Helm 배포는 기존 호환 경로입니다. 새 배포는 [사설 GitOps 런북](gitops-pilot-light.md)을 따릅니다. Argo 인수 후 같은 앱/ESO를 Helm으로 변경하지 않습니다.

기존 [기반 구축 런북](runbook.md)의 GKE 생성·Workload Identity 연결까지 완료한 다음 실행합니다. Terraform은 AWS 파일을 변경하지 않습니다. 앱·ESO 배포는 Bastion에서 Helm으로 진행합니다. 이 경로는 관리형 Argo CD나 Git 자동 동기화를 생성하지 않습니다.

## 1. 사전 조건과 현재 앱 계약

검토 기준은 EMR `d0d80f41a34f34e9ea98e4386db9fac8a4535779`, GitOps `552f7ef4e3a57c30d2eac5ad3819239e73272a53`입니다. EMR의 `feat/gcp-dr-redis-tls` 수정이 포함된 Spring 이미지가 추가로 필요합니다.

- 기존 EMR `AppConfig`는 Redis host/port만 읽습니다. 해당 호환성 수정 없이 환경변수만 넣으면 AUTH/TLS가 적용되지 않습니다.
- 기존 AWS 차트는 GCP values를 적용해도 EBS/EFS StorageClass를 만듭니다. 이번 GitOps의 `charts/emr-gcp-dr`는 동일한 앱 이미지를 사용하는 GCP 전용 차트입니다. 기존 AWS 차트는 바꾸지 않습니다.
- 앱 프로필은 **docker,dr**입니다. AI·MQ·ArangoDB·Bedrock·AI seed Job을 배포하지 않습니다. UI에서 AI 기능은 기존 DR 코드의 503 안내를 사용합니다. 모든 AI 버튼을 숨기는 기능은 추가하지 않습니다.
- `ddl-auto=validate`, `sql.init.mode=never`를 적용하지만 앱 `DataInitializer`의 부서 upsert 등은 남습니다. **외부 복제본에서 앱을 시작하지 않습니다.** 승격된 DB 또는 별도 리허설 DB에만 활성화합니다.
- Cloud SQL의 기존 업무 스키마·질병/약물 마스터·운영자 계정·암호화에 필요한 키를 AWS와 맞춰 준비합니다. 빈 DB를 이 차트로 초기화하지 않습니다.
- DB 복제는 DB 사용자 및 파일을 자동 복사하지 않습니다. Cloud SQL 앱 사용자 생성, Filestore 파일 복사/최종 동기화는 별도입니다. Redis의 기존 로그인 상태는 복제하지 않으며 재로그인을 예상합니다.
- Spring 앱은 같은 Pod의 `127.0.0.1` Auth Proxy에 연결합니다. JDBC의 `sslMode=DISABLED`는 이 loopback 구간에만 적용되고, MySQL 8.4 `caching_sha2_password` 인증을 위해 `allowPublicKeyRetrieval=true`를 사용합니다. Auth Proxy의 private IP 연결과 Proxy→Cloud SQL TLS는 유지됩니다.
- 외부 접속은 HTTPS 전용이므로 앱의 기존 `AUTH_COOKIE_SECURE=true` 설정을 사용해 인증 쿠키에 `Secure`를 붙입니다.
- 두 GKE backend의 access log는 `sampleRate=1000000`으로 설정합니다. 이 필드는 0~1,000,000의 정수 백만분율이므로 1,000,000이 전체 요청을 뜻합니다.

## 2. 로컬 Terraform 설정

`gcp/environments/dr/terraform.tfvars`에 실제 값을 설정합니다.

```hcl
sql_enabled                      = true
redis_enabled                    = true
redis_tls_enabled                = true
filestore_enabled                = true
enable_workload_identity_bindings = true # GKE workload pool 생성 후
service_domain                   = "emr.your-domain.example"
```

`service_domain`을 설정하면 글로벌 IP, DNS 인증, Certificate Manager 인증서·맵, Cloud Armor 요청 제한 정책을 만듭니다. 아직 LB 자체는 생성하지 않으며, 뒤에서 GKE Gateway가 만듭니다. Cloud Armor는 기본 IP별 요청 제한이며 AWS WAF 규칙 전체의 복사본이 아닙니다.

로컬에서 기존 런북처럼 plan을 검토하고 apply합니다. 최초 모듈 이동 plan에서 기존 주소가 `module.security/platform/app`으로 이동하는지, 의도하지 않은 destroy/replace가 없는지 확인합니다. GCP DR에는 별도 Observability 모듈을 배포하지 않습니다.

`terraform output -json service_handoff`의 `dns_authorization` CNAME을 Route 53에 미리 등록합니다. **서비스 A 레코드는 이 단계에서 바꾸지 않습니다.** 인증서 상태가 ACTIVE가 됐는지 확인합니다. 같은 서비스 도메인을 AWS와 GCP에서 각각 인증할 수 있습니다.

PowerShell, 저장소 루트:

```powershell
New-Item -ItemType Directory -Force gcp/build/operator | Out-Null
terraform -chdir=gcp/environments/dr output -json | Set-Content -Encoding utf8 gcp/build/operator/tf-output.json
python gcp/scripts/service.py export --terraform-output gcp/build/operator/tf-output.json --values-output gcp/build/operator/service-inputs.json
python gcp/scripts/handoff.py --help
```

기존 handoff 명령으로 `cluster-dr.yaml`도 다시 생성합니다. `gke/cluster-dr.local.yaml`의 필수 Deployment는 `frontend`, `spring-boot`, 필수 PVC는 `emr-files`로 지정합니다. 운영 도구에는 필드가 제한된 `service-inputs.json`과 `cluster-dr.yaml`만 전달합니다. state나 Terraform 입력 비밀값을 복사하지 않습니다.

## 3. 인터넷이 있는 제작 PC에서 이미지·차트 사전 게시

필요한 이미지 네 개와 차트 두 개를 **AWS 장애 전에** GCP에 준비합니다.

| Artifact Registry | 내용 | 실행 위치/용도 |
| --- | --- | --- |
| emr-images | frontend, Redis 호환 수정이 포함된 spring-boot | GKE의 업무 Pod |
| emr-mirror | Cloud SQL Auth Proxy, external-secrets | Spring Pod의 SQL sidecar, ESO/controller/webhook |
| emr-charts | emr-gcp-dr 0.2.0, external-secrets 2.10.0 | Bastion Helm이 가져오는 Kubernetes 선언 |

앱 이미지는 기존 앱 CI의 테스트·빌드·스캔을 통과한 버전을 사용합니다. 아직 AWS에 없는 수정 브랜치 이미지는 기존 EMR Dockerfile로 제작 PC/CI에서 빌드·스캔 후 GCP에 게시해야 합니다. 이번 변경은 EMR main CI에 GCP 자동 push를 연결하지 않습니다. 배포 산출물 목록에 실제 앱 commit과 digest를 기록합니다.

`crane`과 Helm, Google CLI를 제작 PC에 준비하고 원본 Registry 읽기·대상 Registry 쓰기 인증을 합니다. `crane`은 Docker credential 설정을 사용합니다. Google 서비스 계정 키 파일을 발급할 필요는 없습니다.

```sh
gcloud auth configure-docker asia-northeast3-docker.pkg.dev
python gcp/scripts/mirror.py --terraform-output gcp/build/operator/service-inputs.json --manifest gcp/build/operator/mirror.json
# 원본은 모두 image@sha256:...로 지정하고 계획을 확인한 뒤 실행
python gcp/scripts/mirror.py --terraform-output gcp/build/operator/service-inputs.json --manifest gcp/build/operator/mirror.json --execute --confirm-project PROJECT_ID
```

`mirror.json.example`을 실제 digest로 채웁니다. 도구는 복사 후 대상 digest까지 비교합니다. AWS ECR 이미지를 원본으로 쓴다면 ECR 인증도 제작 PC에서 수행합니다. DR 시점에는 ECR에서 가져오지 않습니다.

```sh
gcloud auth print-access-token | helm registry login asia-northeast3-docker.pkg.dev --username oauth2accesstoken --password-stdin
helm package PATH_TO_GITOPS/charts/emr-gcp-dr --destination gcp/build/operator
helm push gcp/build/operator/emr-gcp-dr-0.2.0.tgz oci://asia-northeast3-docker.pkg.dev/PROJECT_ID/emr-charts
helm pull oci://ghcr.io/external-secrets/charts/external-secrets --version 2.10.0 --destination gcp/build/operator
helm push gcp/build/operator/external-secrets-2.10.0.tgz oci://asia-northeast3-docker.pkg.dev/PROJECT_ID/emr-charts
```

검토한 ESO 2.10.0 차트 archive SHA-256은 `b96e948fff3674638b5d3f9e43886f3796e04739c4b4127929aed2ddac7d1418`, 이미지 digest는 `sha256:7881e1d92c771428f4f180f607b7418515a577094f911fd72cd8740f0234450e`입니다. 차트나 이미지를 바꾸면 테스트 기준도 갱신합니다. Artifact Registry 태그는 immutable이므로 바뀐 차트를 기존 버전으로 덮어쓰지 않습니다.

`deployment/release.json.example`에 실제 이미지 digest와 검증한 앱 revision을 채웁니다. `redis_tls_compatible`은 이 앱 변경을 포함해 검증했다는 릴리스 기록이며 바이너리를 자동 분석하는 기능은 아닙니다.

## 4. DB 사용자·Secret Manager·파일 준비

Cloud SQL의 Users에서 앱 전용 사용자와 비밀번호를 만듭니다. 외부 복제는 사용자를 가져오지 않습니다. 앱 사용자에게 업무 DB의 SELECT/INSERT/UPDATE/DELETE 권한을 주고, 데이터/스키마 이관은 별도 관리자 권한으로 수행합니다. 앱 기동 시 `disease.name_en` 등 기존 스키마가 완성돼 있어야 하며, 누락을 운영 앱의 ALTER로 해결하지 않습니다.

Terraform 앱 secret 컨테이너에 운영자가 다음 JSON 필드를 가진 버전을 추가합니다. 실제 값은 접근 제한된 로컬 파일에서 `gcloud secrets versions add SECRET_ID --data-file=PRIVATE_FILE --project=PROJECT_ID`로 등록합니다.

| JSON 키 | 값/출처 |
| --- | --- |
| MYSQL_USER, MYSQL_PASSWORD | Cloud SQL에 생성한 앱 DB 사용자 |
| JWT_SECRET | 해당 EMR 환경에 맞는 충분한 길이의 키; AWS 세션 연속성 요구를 별도 검토 |
| SPRING_DATA_REDIS_PASSWORD | Memorystore AUTH 문자열 |
| REDIS_CA_PEM | Memorystore가 제공하는 모든 유효 CA의 PEM 묶음 |

Secret은 ESO가 `emr-dr-secrets`로 동기화합니다. 프론트에는 이 Secret을 주입하지 않습니다. Redis의 CA 검증은 유지하며, Memorystore 인증서의 호스트 이름 제약 때문에 CA 모드를 명시합니다. 비밀번호/CA 갱신 뒤에는 `spring-boot` rollout restart와 재접속 검증이 필요합니다.

Filestore를 Bastion에서 마운트하여 디렉터리를 사전 준비합니다. 실제 IP와 share는 output을 사용합니다.

```sh
sudo mkdir -p /mnt/emr-dr
sudo mount -t nfs -o nfsvers=3 FILESTORE_PRIVATE_IP:/emr /mnt/emr-dr
sudo mkdir -p /mnt/emr-dr/certificates /mnt/emr-dr/images
sudo chown 1000:1000 /mnt/emr-dr/certificates /mnt/emr-dr/images
sudo chmod 0770 /mnt/emr-dr/certificates /mnt/emr-dr/images
```

기존 파일은 파일명·DB 참조 경로를 유지해서 복사하고 UID/GID를 맞춥니다. 원본 파일이 AWS Pod의 로컬 디스크에만 있었다면 DB 복제만으로 복구되지 않습니다. 장애 전에 원본 저장 위치와 파일 복제 경로를 확정해야 합니다. 차트는 기존 Filestore를 static PV/PVC로 연결하고 Retain을 사용합니다.

REGIONAL Filestore의 `service_handoff.filestore_location`은 zone이 아닌 region입니다. 새 values와 CSI handle은 이 값을 사용하며 구버전 output의 `filestore_zone`도 호환합니다. 지역 저장소는 GKE CSI 지원표의 최소 버전 `1.33.4-gke.1172000` 이상이 필요합니다. 기존 PV의 zone handle을 region으로 바꾸는 것은 데이터 이전이 아니므로 [별도 이관 주의점](aws-intent-and-dr-readiness.md)을 확인합니다.

버전 검사는 실제 클러스터를 조회하는 `helm upgrade`의 서버 버전을 사용합니다. Helm 3.19의 오프라인 `helm template --kube-version`은 GKE build 번호를 제거하므로 REGIONAL 차트가 안전하게 중단됩니다. 이 오류를 우회하도록 운영 values를 바꾸지 않습니다. 로컬 회귀 테스트는 임시 차트 복사본에 서버 버전 정보를 넣어 경계를 검사하며, 실제 CSI 마운트 성공까지 증명하지 않습니다.

## 5. Bastion에서 ESO와 사전 준비 차트 배포

`service-inputs.json`, `cluster-dr.yaml`, `release.json`, `gcp/scripts`를 IAP로 전달합니다. 이후 명령은 Bastion의 작업 디렉터리 기준입니다. 이미 생성한 격리 kubeconfig를 사용합니다.

```sh
export DR_PROJECT=PROJECT_ID
export KUBECONFIG="$PWD/dr.kubeconfig"
export DR_CONTEXT="gke_${DR_PROJECT}_asia-northeast3_emr-platform-dr"
gcloud auth print-access-token | helm registry login asia-northeast3-docker.pkg.dev --username oauth2accesstoken --password-stdin
python3 scripts/platform_addons.py --terraform-output service-inputs.json --release release.json --output eso-values.json
helm upgrade --install external-secrets oci://asia-northeast3-docker.pkg.dev/PROJECT_ID/emr-charts/external-secrets --version 2.10.0 --namespace external-secrets --create-namespace --kube-context "$DR_CONTEXT" --kubeconfig "$KUBECONFIG" -f eso-values.json --wait --timeout 10m
python3 scripts/service.py prepare --terraform-output service-inputs.json --release release.json --values-output prepare-values.json --config cluster-dr.yaml --kubeconfig "$KUBECONFIG"
python3 scripts/service.py prepare --terraform-output service-inputs.json --release release.json --values-output prepare-values.json --config cluster-dr.yaml --kubeconfig "$KUBECONFIG" --execute --confirm-project "$DR_PROJECT"
```

커스텀 KSA·namespace·cluster 이름이면 위 명령도 Terraform 입력/output에 맞춥니다. ESO는 controller·webhook·cert-controller 세 Pod가 같은 미러 이미지를 사용합니다. `prepare`는 Gateway·Service·SecretStore·PVC를 만들되 업무 Deployment는 만들지 않습니다. 이미 앱이 활성화된 릴리스를 `prepare`로 덮어쓰면 중단합니다.

## 6. 수동 승격 후 앱 활성화

AWS writer 차단과 RPO를 확인한 뒤 운영자가 Cloud SQL replica를 승격합니다. Terraform `sql_role=primary`로 상태를 맞추고 outputs/handoff를 갱신합니다. 복제본의 JSON 값만 primary로 바꿔서는 안 됩니다. 도구가 실제 Cloud SQL instanceType·masterInstanceName도 조회해 replica 배포를 차단합니다.

```sh
python3 scripts/cluster.py activate --config cluster-dr.yaml --execute --confirm-project "$DR_PROJECT"
python3 scripts/service.py activate --terraform-output service-inputs.json --release release.json --values-output active-values.json --config cluster-dr.yaml --kubeconfig "$KUBECONFIG"
python3 scripts/service.py activate --terraform-output service-inputs.json --release release.json --values-output active-values.json --config cluster-dr.yaml --kubeconfig "$KUBECONFIG" --execute --confirm-project "$DR_PROJECT" --confirm-write-authority
python3 scripts/smoke.py --mode active --config cluster-dr.yaml --kubeconfig "$KUBECONFIG" --execute --confirm-project "$DR_PROJECT"
kubectl --context "$DR_CONTEXT" -n bitcomputer wait --for=condition=Programmed gateway/emr-dr --timeout=600s
kubectl --context "$DR_CONTEXT" -n bitcomputer get httproute emr-dr -o yaml
```

HTTPRoute의 현재 generation에 대해 Accepted·ResolvedRefs가 True인지 확인합니다. 외부 LB 연결은 노드의 인터넷 egress를 켜지 않습니다. 사용자는 Google 관리형 글로벌 LB를 통해 사설 Pod로 들어옵니다.

새 차트는 각 앱에 HPA(CPU 70%, 최소 2·최대 6)와 PDB(`minAvailable: 1`)를 만듭니다. HPA 사용 시 Deployment에 replicas를 선언하지 않으며, HPA를 끄면 `replicas`를 사용합니다. 존에는 `DoNotSchedule` 분산과 `nodeTaintsPolicy: Honor`, 노드에는 부드러운 분산을 적용합니다. 앱 `prepare` 상태에는 HPA/PDB도 생성하지 않습니다. 새 노드 풀 예제는 3존을 사용하고 activate 이후 존별 최소 1·최대 3개로 확장합니다. 실제 처리량을 보장하는 수치는 아니므로 quota·Pod requests·DB 연결 수를 함께 검증합니다.

`standby`의 노드 0 전환은 클러스터 autoscaler를 먼저 끕니다. 남아 있는 HPA가 직접 노드를 만들지는 않습니다. PDB는 관리 작업을 지연시킬 수 있으므로 트래픽이 없다는 확인과 노드 축소 완료 확인이 필요합니다.

**인터넷이 되는 운영자 PC**에서 DNS 전환 전 검사:

```sh
curl --resolve emr.your-domain.example:443:GCP_GLOBAL_IP https://emr.your-domain.example/healthz
```

브라우저 테스트는 운영자 PC hosts override 또는 별도 리허설 도메인을 이용합니다. NAT가 없는 Bastion에서 공용 LB에 curl을 보내는 검사는 이 네트워크의 외부 접속 검사가 아닙니다. 로그인 → 환자 조회/접수 → 진료 저장/완료 → 수기 진단서 저장/PDF 조회를 확인하고 AI 제한도 확인합니다. 이 기능 검증을 마친 후 Route 53 A 레코드를 사람이 전환합니다.

서비스 안정화 후 이전 차트/이미지 버전으로 되돌릴 때도 DB 스키마·데이터 호환성을 확인합니다. `helm rollback`이 DB나 파일을 과거로 복원하지는 않습니다. failback은 AWS를 새 standby로 복구 → GCP 변경 데이터·파일 역동기화 → GCP 쓰기 정지 → 최종 동기화·업무 검증 → Route 53 복귀 순서로 수행합니다. 상세 결정 항목은 [기존 런북](runbook.md)의 failback 절을 따릅니다.

## 참고 문서

- [Private Google Access 설정](https://docs.cloud.google.com/vpc/docs/configure-private-google-access)
- [Private Services Access](https://docs.cloud.google.com/vpc/docs/private-services-access)
- [GKE에서 Cloud SQL Auth Proxy 사용](https://docs.cloud.google.com/sql/docs/mysql/connect-kubernetes-engine)
- [Cloud SQL Auth Proxy의 MySQL 8.4 이상 필수 설정](https://docs.cloud.google.com/sql/docs/mysql/connect-auth-proxy#required_configurations_for_using_the_cloud_sql_auth_proxy_with_mysql_84_and_later)
- [GKE Gateway 인증서](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/secure-gateway)
- [GKE HealthCheck/Cloud Armor 정책](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/configure-gateway-resources)
- [GKE Gateway HTTP access logging](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/configure-gateway-resources#http_access_logging)
- [ESO의 GKE Workload Identity 인증](https://external-secrets.io/latest/provider/google-secrets-manager/)
- [Memorystore CA 관리](https://docs.cloud.google.com/memorystore/docs/redis/manage-in-transit-encryption)
