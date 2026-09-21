# prod 구축 — 테라폼 층 완성 · Helm 차트 · ArgoCD

2026-09-03. NAT 없는 EKS PoC(계정 987622176301, `bitcomputer-poc`)에서 검증된 형상을
**prod 목표값**으로 옮긴다. 두 레포에 브랜치 하나씩. 병합은 검토 뒤.

```
bitcomputer-infra    feat/prod-layers    테라폼 20·30·40·45 + 10·15·bootstrap 수정 + eksctl prod
bitcomputer-gitops   feat/helm-chart     Helm umbrella 차트 + ArgoCD Application + 미러 스크립트
```

이 문서가 두 브랜치의 **계약**이다. 이름·변수·출력·values 키를 여기 적힌 대로 쓴다.
한쪽이 바뀌면 여기부터 고친다.

---

## 0. 확정 사항 (질문 끝난 것)

| 항목 | 결정 |
|---|---|
| 환경 | prod. 사이징은 infra README 목표값 |
| 노드 | eksctl 관리형 노드그룹은 `system` 하나(t3.medium 1~2). general·ai 는 **Karpenter** |
| Karpenter general | t3.small / medium / large 중 파드가 들어가는 가장 싼 것(사실상 small 기본). 상한 cpu 8 |
| Karpenter ai | c6i.xlarge, taint `workload=ai`, 상한 cpu 8 (=2대) |
| Karpenter 설치 | gitops(ArgoCD Application). IAM 은 테라폼 `45-karpenter` |
| 파드 스케일 | HPA CPU 70%. xray-storage 를 EFS(RWX) 로 옮겨 xraygraph 도 2개까지 |
| 적재 | Job(PostSync 훅) 유지. initContainer 아님 |
| 시크릿 | prod = ESO ExternalSecret. poc values 는 수동 Secret |
| kustomize 뼈대 | 지운다. `poc/` 는 남긴다 |
| ArgoCD | **EKS Capability(AWS 관리형).** GitHub = CodeConnections, ECR = Capability Role IAM. 토큰 갱신 CronJob 없음. Identity Center 필수 (2026-09-04 변경, 1.13·2.7절) |
| CloudFront | 코드는 넣되 `enable_cloudfront=false`. ALB 생긴 뒤 켠다 |
| 테라폼 CI · 클러스터 생성 자동화 | **이번에 안 한다.** 다만 CI 가 eksctl 을 돌릴 수 있게 terraform 역할 권한은 넣어 둔다(09-04) |
| 적재 Job | PostSync 훅 **아님**(09-04 변경). 관리형 Argo CD 의 sync timeout 120초와 충돌. 이름에 이미지 태그를 넣은 일반 Job + sync-wave |
| 미러 갱신 | gitops 소유. 월 1회 + 보안 공지 시 즉시. 버전은 `mirror-images.sh` 상단 변수, CI 가 `argocd/platform-*.yaml` 과 대조. 낡음 감지 = ECR Inspector 지속 스캔 (09-04 확정) |
| 로그·모니터링 | 범위 밖. 다만 `enable_cloudwatch_observability` 토글(monitoring 엔드포인트 · 노드 역할 정책)과 애드온 주석은 둔다 |
| VPC 엔드포인트 비용 | 14종 x 3 AZ ≈ $414/월. 알고도 NAT 없이 간다(보안 우선, 09-04) |

---

## 1. 테라폼 (bitcomputer-infra)

### 1.1 관례 (기존 코드를 따른다)

- 모듈 입력에 `name_prefix`, `common_tags` 를 받고 `merge(var.common_tags, {Name = ...})`.
  루트 provider 의 `default_tags` 가 있어도 모듈은 `common_tags` 를 받는다 — 기존 10·15 와 같다.
- 파일명은 `10-xxx.tf` 번호 접두사. `variables.tf` `outputs.tf` `versions.tf` `README.md` 필수.
- `versions.tf`: terraform `>= 1.16.0, < 2.0.0`, aws `>= 6.24.0, < 7.0.0`. `random` 은 `~> 3.6`.
- 주석은 한국어. **왜** 를 적는다. 자명한 것은 적지 않는다.
- 비밀 평문 금지. 비밀번호는 `random_password` → Secrets Manager. tfvars 에 비밀 없음.
- 이름: `${name_prefix}-<자원>` (= `emr-platform-prod-rds`). 이미 존재하는 리소스 이름 패턴을 깨지 않는다.

### 1.2 수정: `modules/10-network`

- 변수 `cluster_name` (string, 필수) 추가.
- `aws_subnet.private_app` 태그 추가:
  - `"kubernetes.io/cluster/${var.cluster_name}" = "shared"` — eksctl 이 기존 서브넷을 받을 때 요구.
  - `"karpenter.sh/discovery" = var.cluster_name` — EC2NodeClass 의 subnetSelectorTerms 가 이 태그를 본다.
- data 서브넷은 손대지 않는다.
- README 에 두 태그의 이유.

### 1.3 수정: `modules/15-vpc-endpoints`

`interface_endpoint_services` 에 `"logs"`, `"ec2messages"` 추가(총 14). 주석: logs = CloudWatch
로그·Fluent Bit, ec2messages = SSM 세션 채널. `sqs` = Karpenter 인터럽션 큐, `eks` = bastion 의
`aws eks update-kubeconfig`, `elasticfilesystem` = EFS CSI 컨트롤러 라고 이유를 붙인다.

### 1.4 수정: `00-bootstrap`

- `50-ecr.tf` 저장소 추가 (전부 IMMUTABLE):
  `emr/mirror/karpenter/controller`, `emr/mirror/karpenter/karpenter`(차트), `emr/mirror/metrics-server`,
  `emr/mirror/external-secrets`. (~~argocd · redis · aws-cli~~ — 관리형 Argo CD 전환으로 제거, 09-04.)
  이미 있는 `emr/mirror/arangodb`, `emr/mirror/aws-load-balancer-controller` 도 코드에 넣는다(콘솔로 만든 것 — import 안내를 README 에).
  `emr/seed-data` 는 실제 ECR 에 없고 `emr/seeder` 가 있다. **`emr/seeder` 로 고친다** (import 안내).
- `35-github-oidc-gitops.tf` 신설: 역할 `${project_name}-github-actions-gitops`.
  신뢰 sub 두 형식(immutable 포함): `repo:HappyGladDelightedJoy@322084619/bitcomputer-gitops@1353378926:ref:refs/heads/main`
  과 `repo:HappyGladDelightedJoy/bitcomputer-gitops:ref:refs/heads/main`, 그리고 태그 `refs/tags/chart-v*`.
  권한: `ecr:GetAuthorizationToken` 전체 + `emr/charts/bitcomputer` 에 push(BatchCheckLayerAvailability,
  CompleteLayerUpload, InitiateLayerUpload, PutImage, UploadLayerPart, BatchGetImage, DescribeImages).
  output `github_actions_gitops_role_arn`.

### 1.5 신설: `modules/20-security`

| 파일 | 자원 |
|---|---|
| `10-security-groups.tf` | `${p}-data-sg`: ingress 3306·6379·5671·2049, 소스 = `private_app_subnet_cidrs` 각각(for_each). egress 없음. `${p}-bastion-sg`: ingress 없음, egress all |
| `20-kms.tf` | RDS 키 + `alias/${p}-rds`, `enable_key_rotation = true`, 삭제 대기 30일 |
| `30-iam-bastion.tf` | 역할 `${p}-bastion` (ec2 trust) + `AmazonSSMManagedInstanceCore` + 인라인 `eks:DescribeCluster/ListClusters`. 인스턴스 프로파일 같은 이름 |
| `40-waf.tf` | provider `aws.us_east_1`. WebACL `${p}-cloudfront`, scope CLOUDFRONT, 규칙 `AWSManagedRulesCommonRuleSet`, `AWSManagedRulesKnownBadInputsRuleSet`, 기본 allow, 메트릭 on |
| `50-acm.tf` | `count = var.domain_name != "" ? 1 : 0`, us_east_1, DNS 검증. 레코드는 만들지 않는다(Route53 없음) — 검증 CNAME 을 output |

입력: `name_prefix` `common_tags` `vpc_id` `private_app_subnet_cidrs` `domain_name`(default "").
`configuration_aliases = [aws.us_east_1]`.
출력: `data_sg_id` `bastion_sg_id` `bastion_instance_profile_name` `rds_kms_key_arn` `waf_web_acl_arn`
`acm_certificate_arn`(없으면 null) `acm_validation_records`.

### 1.6 신설: `modules/30-data`

| 파일 | 자원 |
|---|---|
| `10-rds.tf` | 서브넷 그룹(data 서브넷 3), 파라미터 그룹 family `mysql8.4` (`slow_query_log=1`, `long_query_time=2`), `aws_db_instance` |
| `20-efs.tf` | `aws_efs_file_system`(encrypted, generalPurpose, elastic, lifecycle `transition_to_ia`), 마운트 타깃 ×3(data 서브넷, data_sg) |
| `30-log-s3.tf` | `${p}-logs-${account}`: SSE-S3, 퍼블릭 차단, 버저닝 off, 90일 만료 |
| `35-xray-s3.tf` | `${p}-xray-${account}`: SSE-S3, 퍼블릭 차단, 버저닝 on, 비현재 버전 30일 |
| `40-redis.tf` | 서브넷 그룹, `aws_elasticache_replication_group`: engine redis, `redis_engine_version`, node `redis_node_type`, `num_cache_clusters = 1 + redis_replicas`, `multi_az_enabled`·`automatic_failover_enabled` = replicas>0, `at_rest_encryption_enabled = true`, `transit_encryption_enabled`/`transit_encryption_mode` = `redis_transit_encryption_*`(기본 `false`/`null` — 앱이 평문 6379. 단계 전환 절차는 루트 README 'Redis 전송 암호화·AUTH 단계 활성화' 참고), AUTH 토큰 배선은 아직 없음(ephemeral 자원이 이 저장소의 mock_provider 기반 unit test 를 깨뜨려 다음 PR 로 미룸), 스냅샷 보존 7일 |
| `50-amazon-mq.tf` | `random_password`(24, 특수문자 제외 — RabbitMQ 사용자명·URL 안전), `aws_secretsmanager_secret` `${p}/amazonmq` + version `{username,password,host}`(host 는 브로커 생성 뒤 값이라 `depends_on` 순환 없음 — 브로커 → 시크릿 순), `aws_mq_broker`: RabbitMQ, `mq_engine_version`, `mq_instance_type`, `deployment_mode`, subnet 3(CLUSTER) 또는 1(SINGLE), data_sg, `publicly_accessible=false`, `authentication_strategy=simple`, `auto_minor_version_upgrade=true`, logs general, `encryption_options { use_aws_owned_key = true }`, 유지보수 월 17:00 UTC |
| `60-aws-backup.tf` | vault `${p}`, plan 일 1회 03:00 UTC 보존 `backup_retention_days`, selection: RDS arn + EFS arn + 태그 `Backup=true`(EBS). 역할 `AWSBackupServiceRolePolicyForBackup` |

RDS 값: `engine mysql`, `engine_version = var.rds_engine_version`(default "8.4"), `instance_class`,
`allocated_storage 20`, `max_allocated_storage 100`, `storage_type gp3`, `storage_encrypted + kms_key_id`,
`multi_az`, `db_name "bitcomputer"`, `username "emr_admin"`, `manage_master_user_password = true`,
`backup_retention_period`, `deletion_protection`, `skip_final_snapshot = false`,
`final_snapshot_identifier`, `enabled_cloudwatch_logs_exports = ["error","slowquery"]`,
`auto_minor_version_upgrade = true`, `publicly_accessible = false`, `apply_immediately = false`.

입력(기본값 = prod 목표):
`name_prefix` `common_tags` `vpc_id` `private_data_subnet_ids` `data_sg_id` `rds_kms_key_arn`
`rds_instance_class="db.t3.medium"` `rds_engine_version="8.4"` `rds_multi_az=true`
`rds_backup_retention_days=7` `rds_deletion_protection=true`
`redis_node_type="cache.t3.medium"` `redis_engine_version="7.1"` `redis_replicas=1`
`mq_instance_type="mq.m7g.medium"` `mq_engine_version="4.2"` `mq_deployment_mode="CLUSTER_MULTI_AZ"` `mq_username="emradmin"`
`efs_transition_to_ia="AFTER_30_DAYS"` `backup_retention_days=7`.

출력: `rds_address` `rds_port` `rds_master_user_secret_arn` `redis_primary_endpoint` `redis_port`
`mq_amqps_endpoint`(host 만, 포트 5671 별도) `mq_secret_arn` `efs_id` `xray_bucket` `logs_bucket` `backup_vault_name`.

### 1.7 신설: `modules/40-platform`

| 파일 | 자원 |
|---|---|
| `10-bastion.tf` | AMI = SSM 파라미터 `/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64`. t3.medium, gp3 20 encrypted, `private_app_subnet_id`(a), bastion_sg, 프로파일, IMDSv2 required, 공인 IP 없음. user_data: dnf 로 git·jq, 바이너리 kubectl(EKS 버전)·helm·eksctl 설치, `aws eks update-kubeconfig` 는 안내만(클러스터가 아직 없을 수 있다) |
| `20-cloudfront.tf` | `count = enable_cloudfront`. `aws_cloudfront_vpc_origin`(alb_arn, HTTP only 80), distribution: 기본 동작 viewer redirect-to-https, allowed all methods, 관리형 cache policy `CachingDisabled`(4135ea2d-c560-4c4e-b0f0-3a0e0d5e2d7c), origin request `AllViewer`(216adef6-5c7f-47e4-b989-5492eafa07d3), `web_acl_id = waf_web_acl_arn`, 인증서 = domain_name 있으면 ACM 아니면 기본. price_class 200 |
| `30-waf-association.tf` | CLOUDFRONT 스코프는 distribution 의 `web_acl_id` 로 붙는다 — 별도 association 자원이 없다. 이 파일은 그 설명과 output 만 |

입력: `name_prefix` `common_tags` `private_app_subnet_id` `bastion_sg_id` `bastion_instance_profile_name`
`cluster_name` `enable_cloudfront=false` `alb_arn=""` `waf_web_acl_arn` `acm_certificate_arn=null` `domain_name=""`.
`enable_cloudfront && alb_arn == ""` 면 validation 으로 막는다.
출력: `bastion_instance_id` `cloudfront_domain_name`(null 가능) `cloudfront_distribution_id`.

### 1.8 신설: `modules/45-karpenter`

전체가 `count = var.enable_karpenter ? 1 : 0`. 클러스터가 있어야 OIDC 를 읽는다.

| 파일 | 자원 |
|---|---|
| `10-data.tf` | `data.aws_eks_cluster`(cluster_name), `data.aws_iam_openid_connect_provider`(url = identity oidc issuer), `data.aws_caller_identity`, `data.aws_partition` |
| `20-controller-role.tf` | 역할 `${p}-karpenter-controller`, 신뢰 = OIDC, 조건 `sub = system:serviceaccount:karpenter:karpenter`, `aud = sts.amazonaws.com`. 정책 = Karpenter v1 공식 컨트롤러 정책(getting-started CloudFormation 의 KarpenterControllerPolicy 를 HCL 로. 태그 조건 `karpenter.sh/nodepool` 등 유지). `iam:PassRole` 은 노드 역할로 한정. `iam:*InstanceProfile*` 도 공식 정책대로 두되 **EC2NodeClass 는 `instanceProfile` 을 쓴다**(IAM 은 VPC 엔드포인트가 없어 런타임 IAM 호출을 피한다) |
| `30-node-role.tf` | 역할 `${p}-karpenter-node`(ec2 trust) + `AmazonEKSWorkerNodePolicy` `AmazonEKS_CNI_Policy` `AmazonEC2ContainerRegistryPullOnly` `AmazonSSMManagedInstanceCore`. 인스턴스 프로파일 `${p}-karpenter-node`. `aws_eks_access_entry`(type `EC2_LINUX`, principal = 노드 역할) |
| `40-interruption.tf` | SQS `${cluster_name}`(Karpenter 관례: 큐 이름 = 클러스터 이름), 보존 300s, SSE. 큐 정책 events+sqs. EventBridge 규칙 4: `aws.health` scheduled change, `aws.ec2` spot interruption warning, rebalance recommendation, instance state-change → 큐 |

입력: `name_prefix` `common_tags` `cluster_name` `enable_karpenter=false`.
출력(disable 면 null): `controller_role_arn` `node_role_arn` `node_instance_profile_name` `interruption_queue_name`.

### 1.9 `environments/prod`

- `30-modules.tf` 에 `security`(providers `aws.us_east_1` 전달), `data`, `platform`, `karpenter` 배선. 10-network 에 `cluster_name`.
- `40-outputs.tf`: gitops `envs/prod/values.yaml` 에 옮겨 적는 값 전부 —
  `rds_address` `rds_master_user_secret_arn` `redis_primary_endpoint` `mq_amqps_endpoint` `mq_secret_arn`
  `efs_id` `xray_bucket` `logs_bucket` `vpc_id` `private_app_subnet_ids` `karpenter_controller_role_arn`
  `karpenter_node_instance_profile_name` `karpenter_interruption_queue_name` `bastion_instance_id`
  `cloudfront_domain_name` `github_actions_gitops_role_arn` 는 bootstrap 쪽.
- `variables.tf` 추가: `cluster_name`(default "emr-platform-prod") `enable_karpenter`(false) `enable_cloudfront`(false)
  `alb_arn`("") `domain_name`("").
- `terraform.tfvars.example` 갱신 + 3단계 apply 주석.
- `environments/dev` 는 손대지 않는다.

### 1.10 `eksctl/cluster-prod.yaml`

- `metadata`: name `emr-platform-prod`, region, `version: "1.34"`(PoC 실측 1.34).
- `vpc.id` + `vpc.subnets.private.{ap-northeast-2a,b,c}.id` 자리표시자 `subnet-REPLACE-a` 식. 상단 주석에 `terraform -chdir=environments/prod output -json private_app_subnet_ids` 안내.
- `vpc.clusterEndpoints: {privateAccess: true, publicAccess: false}`.
- `accessConfig.authenticationMode: API_AND_CONFIG_MAP`(Karpenter 노드 access entry 용).
- `iam.withOIDC: true`, serviceAccounts: `aws-load-balancer-controller`(kube-system, wellKnown), `ebs-csi-controller-sa`, `efs-csi-controller-sa`,
  `llm-gateway`(bitcomputer, Bedrock attachPolicy — PoC 것 그대로, 계정 ID 는 `ACCOUNT_ID` 자리표시자 아님 — 987622176301 고정),
  `external-secrets`(external-secrets ns: `secretsmanager:GetSecretValue`, `DescribeSecret`, `ListSecrets` on `arn:aws:secretsmanager:ap-northeast-2:987622176301:secret:emr-platform/prod/*` + RDS 관리 시크릿 `rds!*`),
  (~~`argocd-ecr-credentials`~~ — 관리형 전환으로 제거, 09-04.)
- `addons`: vpc-cni, coredns, kube-proxy, aws-ebs-csi-driver, aws-efs-csi-driver.
- `managedNodeGroups`: `system` t3.medium desired 1 min 1 max 2, volume 30, privateNetworking, AZ 3, label `workload: system`. **general·ai 없음** — Karpenter.
- `cloudWatch.clusterLogging.enableTypes: ["api","audit"]`.
- 주석에 순서: 테라폼 1차 → 이 파일 → 테라폼 2차(enable_karpenter) → gitops.

### 1.13 신설: `modules/47-argocd` · `eksctl/argocd-capability.yaml` (2026-09-04)

- `10-capability-role.tf`: 역할 `${name_prefix}-argocd-capability`. 신뢰 `capabilities.eks.amazonaws.com`
  (`sts:AssumeRole` + `sts:TagSession`). 정책: `AmazonEC2ContainerRegistryPullOnly` +
  인라인 `codeconnections:UseConnection`·`GetConnection`(이 connection ARN 만).
- `20-codeconnections.tf`: `aws_codeconnections_connection` `${name_prefix}-github`, provider GitHub.
  PENDING 으로 생성, 콘솔 승인 뒤 AVAILABLE.
- `30-cluster-access.tf`: `aws_eks_access_policy_association`(AmazonEKSClusterAdminPolicy, cluster 스코프),
  `enable_cluster_access` 로 게이팅 — access entry 는 capability 가 만든다.
- 출력: `capability_role_arn` `codeconnections_connection_arn` `codeconnections_connection_status`
  `gitops_repo_url`(CodeConnections repoURL 완성형) `cluster_arn`.
- `environments/prod`: `module.argocd` 배선, 변수 `enable_argocd_cluster_access`(기본 false),
  출력 `argocd_capability_role_arn` `argocd_codeconnections_status` `argocd_gitops_repo_url` `argocd_cluster_arn`.
- `eksctl/argocd-capability.yaml`: `capabilities[0]` type ARGOCD, roleArn, `deletePropagationPolicy: RETAIN`,
  `configuration.argocd.namespace: argocd`, `awsIdc.idcInstanceArn`·`idcRegion`, `rbacRoleMappings` ADMIN.
  Identity Center 인스턴스·사용자 id 는 자리표시자.
- 안 하는 것: UI 용 `eks-capabilities` VPC 엔드포인트(공개 URL + IdC 인증으로 시작), 최소 권한 RBAC.

### 1.14 09-04 점검에서 고친 것

- `eksctl/cluster-prod.yaml`: `clusterEndpoints.publicAccess=false` 대신 **`privateCluster: {enabled, skipEndpointCreation}`**.
  eksctl 이 IRSA·애드온을 K8s API 로 만들어야 해서 생성 중엔 public 이 열렸다 닫힌다. 노트북·CI 러너에서 만들 수 있다.
- `modules/40-platform/40-bastion-eks-access.tf`: Bastion 역할 access entry + ClusterAdmin (`enable_bastion_cluster_access`).
  20-security 출력 `bastion_role_arn` 추가.
- `modules/15-vpc-endpoints` · `45-karpenter`: `enable_cloudwatch_observability` → `monitoring` 엔드포인트, 노드 역할 `CloudWatchAgentServerPolicy`.
  eksctl 에 `amazon-cloudwatch-observability` 애드온 주석.
- `00-bootstrap/60-ecr-scanning.tf`: registry ENHANCED · CONTINUOUS_SCAN.
- `00-bootstrap/40-github-actions-permissions.tf`: 인라인 정책 verbs, `eksctl-emr-platform-*` 역할/정책/프로파일, EKS OIDC 공급자,
  서비스 연결 역할, PassRole `eks`·`capabilities.eks`, 승인 관리형 정책 확장.

### 1.11 문서

- 루트 README: 구조 트리에 45 추가, 구축 순서를 3단계 apply 로, "이 브랜치에서 바뀐 것" 절.
- 각 모듈 README 갱신(20·30·40 은 기존 내용 유지 + 실제 파일에 맞춤).

### 1.12 검증 (구현자가 돌린다)

```bash
docker run --rm -v "$PWD:/w" -w /w hashicorp/terraform:1.16 fmt -check -recursive
docker run --rm -v "$PWD/environments/prod:/w" -w /w hashicorp/terraform:1.16 init -backend=false
docker run --rm -v "$PWD/environments/prod:/w" -w /w hashicorp/terraform:1.16 validate
# 00-bootstrap 도 같은 방식
```
`validate` 는 `enable_karpenter=true`, `enable_cloudfront=true` 조합도 통과해야 한다(변수 파일로).
Windows Git Bash 에서 docker 볼륨 경로는 `MSYS_NO_PATHCONV=1` 을 앞에 둔다.

---

## 2. Helm 차트 + ArgoCD (bitcomputer-gitops)

### 2.1 레포 구조

```
charts/bitcomputer/
  Chart.yaml                 name bitcomputer, version 0.1.0, appVersion "poc", kubeVersion ">=1.30"
  values.yaml                기본값 = prod 형상 (아래 2.2)
  values-poc.yaml            지금 클러스터
  values-gcp-dr.yaml         3-tier
  templates/
    _helpers.tpl             이름·라벨(app.kubernetes.io/name = 앱 이름, 지금 매니페스트와 같다)
    _app.tpl                 define "bitcomputer.app": Deployment·Service·HPA
    apps.yaml                range .Values.apps → include "bitcomputer.app"
    configmap.yaml           bitcomputer-config ← .Values.config (키 순서 = 지금 10-config)
    externalsecret.yaml      externalSecrets.enabled 일 때
    storage.yaml             StorageClass gp3(WaitForFirstConsumer, tagSpecification Backup=true)·efs, PVC images-storage(efs RWX)·arango-data(gp3)·xray-storage(**efs RWX**)
    arangodb.yaml            ai.enabled 일 때. Deployment(Recreate)·Service·init Job — poc/20 그대로
    gateway.yaml             GatewayClass·LoadBalancerConfiguration(scheme)·Gateway·HTTPRoute
    targetgroups.yaml        default-tgc + spring-boot·xraygraph·frontend TGC (poc/40 그대로)
    seed-jobs.yaml           seed-data · seed-xray (PostSync, BeforeHookCreation)
    serviceaccounts.yaml     llm-gateway (IRSA 애노테이션)
envs/prod/values.yaml        테라폼 output 값 + 이미지 태그. ArgoCD multi-source 가 읽는다
platform/
  gateway-api-crds/          v1.2.1 standard CRD yaml 을 vendoring (인터넷 없음)
  aws-load-balancer-controller/  application.yaml (미러 차트 + valuesObject)
  external-secrets/          application.yaml + clustersecretstore.yaml
  metrics-server/            application.yaml
  karpenter/                 application.yaml + resources/ec2nodeclass.yaml + nodepool-general.yaml + nodepool-ai.yaml (두 번째 Application)
argocd/
  root-app.yaml              app-of-apps: path argocd/
  platform-*.yaml            platform 각 컴포넌트 Application (sync-wave 순)
  bitcomputer.yaml           multi-source Application
bootstrap/                   cluster-in-cluster.yaml(클러스터 ARN 등록) · appproject-default.yaml(sourceNamespaces) · root-app.yaml
                             (argocd-values.yaml 은 관리형 전환으로 삭제, 09-04)
scripts/mirror-images.sh     public → ECR 미러 (이미지·차트)
.github/workflows/chart.yml  lint · template ×3 · kubeconform / 태그 chart-v* 에 package+push
README.md                    구조·순서 갱신. "지금은 PoC 다" 절은 poc/ 로 옮김
apps/ overlays/              삭제
```

### 2.2 values 스키마

```yaml
global:
  registry: 987622176301.dkr.ecr.ap-northeast-2.amazonaws.com
  imagePullPolicy: IfNotPresent
ai:
  enabled: true              # false = arangodb·xraygraph·flask-radiology·llm-gateway·prescription·certificate·validation-agent·seed-xray 끔. spring·frontend 만
config: {}                   # ConfigMap 전체 키. 값은 지금 poc/10-config.yaml. 호스트류는 envs/prod 가 덮는다
externalSecrets:
  enabled: true
  refreshInterval: 1h
  storeRef: { name: aws-secrets-manager, kind: ClusterSecretStore }
  rds:  { secretArn: "" }    # MYSQL_PASSWORD ← .password
  mq:   { secretArn: "" }    # RABBITMQ_PASSWORD · SPRING_RABBITMQ_PASSWORD ← .password
  app:  { secretName: emr-platform/prod/app }   # JWT_SECRET · ARANGO_PASSWORD · ARANGO_ROOT_PASSWORD · BOOTSTRAP_SUPERUSER_PASSWORD · LLM_API_KEY
storage:
  efs: { fileSystemId: "" }
  images: { size: 5Gi }
  arango: { size: 20Gi }
  xray:   { size: 20Gi }
arangodb:
  image: { repository: emr/mirror/arangodb, tag: "3.12" }
  resources: {...}
gateway:
  scheme: internal           # poc 는 internet-facing
serviceAccounts:
  llmGateway: { roleArn: "" }
seed:
  data: { enabled: true, seedMaster: "1", seedGraph: "1", image: { repository: emr/seeder, tag: "" } }
  xray: { enabled: true }    # xraygraph 이미지를 쓴다
apps:
  spring-boot:
    image: { repository: emr/spring-boot, tag: "" }
    port: 8080
    nodeGroup: general
    probes: { readiness: /actuator/health, startup: /actuator/health }
    resources: { requests: {cpu: 250m, memory: 768Mi}, limits: {memory: 1536Mi} }
    autoscaling: { min: 1, max: 3, cpu: 70 }
    volumes: [{ name: images, claim: images-storage, mountPath: /app/BitComputer/images }]
  frontend:        port 3000, /healthz, 1~3
  llm-gateway:     port 8003, /health, 1~3, serviceAccount llm-gateway, ai
  prescription-api: image emr/prescription, port 8001, command [...], 1~2, ai
  certificate-api:  image emr/prescription, port 5001, command [...], 1~2, ai
  validation-agent: port 8002, /health, 1~2, ai
  xraygraph:       port 8000, nodeGroup ai, strategy Recreate 제거(EFS 라 불필요), initContainers squid-loader(flask-radiology 이미지), command init_db+uvicorn, 1~2, volumes storage(xray-storage)·weights(emptyDir), ai
  flask-radiology: port 5000, /api/ai/is_running, nodeGroup ai, 1~2, volumes images, ai
```
- 각 app 에 `ai: true` 가 있으면 `ai.enabled=false` 일 때 렌더되지 않는다.
- `nodeGroup: ai` 면 `nodeSelector workload=ai` + toleration. `general` 이면 `nodeSelector workload=general`.
  Karpenter NodePool 이 그 라벨을 단다.
- `tag` 가 비면 `.Chart.AppVersion`. **latest 금지**(helper 에서 `fail`).
- HPA 는 `autoscaling.max > 1` 일 때만. `replicas` 는 HPA 있으면 안 적는다.
- `values-poc.yaml`: `global.imagePullPolicy: Always`, 태그 전부 `poc`, `externalSecrets.enabled: false`, `gateway.scheme: internet-facing`,
  `storage.efs.fileSystemId: fs-0b8f054efecd029ee`, `serviceAccounts.llmGateway.roleArn: ""`(eksctl 이 만든 SA 를 쓰므로 SA 템플릿 끔 → `serviceAccounts.llmGateway.create: false`), 호스트 = 지금 10-config 값.
- `values-gcp-dr.yaml`: `ai.enabled: false`, `config.SPRING_PROFILES_ACTIVE: "prod,dr"`, `config.LLM_PROVIDER: stub`, `seed.data.seedGraph: "0"`, `seed.xray.enabled: false`, gateway 는 GKE 라 `gateway.enabled: false`(변수 추가).

`helm template -f values-poc.yaml` 결과가 지금 `poc/*.yaml` 과 **의미상 같아야** 한다(리소스 목록·이미지·포트·프로브·볼륨). 구현자가 diff 로 확인하고 다른 곳을 README 에 적는다.

### 2.3 platform Application 들

| 컴포넌트 | 소스 | 핵심 values / 비고 | wave |
|---|---|---|---|
| gateway-api-crds | 이 레포 `platform/gateway-api-crds/`(vendored v1.2.1 standard) | `ServerSideApply=true`, `Replace=true` | -3 |
| aws-load-balancer-controller | `oci://<ecr>/emr/mirror/aws-load-balancer-controller` chart 1.14.x(=app v3.5.0) | clusterName, region, vpcId, `serviceAccount.create=false name=aws-load-balancer-controller`, `controllerConfig.featureGates` 에 ALBGatewayAPI/NLBGatewayAPI, image 미러, nodeSelector `workload: system` | -2 |
| external-secrets | 미러 chart 2.10.0 | `serviceAccount.create=false name=external-secrets`, image 미러, nodeSelector system + `ClusterSecretStore aws-secrets-manager`(provider aws, region, auth jwt SA external-secrets) | -2 |
| metrics-server | 미러 chart(v0.9.0) | image 미러, nodeSelector system | -2 |
| karpenter | 미러 chart 1.14.1 | `settings.clusterName`, `settings.interruptionQueue`, `settings.isolatedVPC: true`(NAT 없는 VPC라 pricing/IAM API 호출을 건너뛴다), `serviceAccount.annotations.eks.amazonaws.com/role-arn`, `controller.image.repository` 미러, `replicas: 1`, nodeSelector system, `dnsPolicy: Default` | -2 |
| karpenter-resources | 이 레포 `platform/karpenter/resources/` | EC2NodeClass `default`: `amiSelectorTerms alias al2023@latest`, `instanceProfile`(테라폼 output), subnetSelector·securityGroupSelector 태그 `karpenter.sh/discovery`, `metadataOptions httpTokens required`. NodePool `general`(t3.small/medium/large, on-demand, label workload=general, limits cpu 8 memory 16Gi, consolidation WhenEmptyOrUnderutilized 1m, expireAfter 720h). NodePool `ai`(c6i.xlarge, taint workload=ai NoSchedule, label workload=ai, limits cpu 8) | -1 |
| bitcomputer | multi-source: chart `oci://<ecr>/emr/charts` `bitcomputer` `targetRevision 0.1.0` + ref `values` = 이 레포 `envs/prod/values.yaml` | `syncPolicy automated prune selfHeal`, `CreateNamespace=true`, namespace bitcomputer | 0 |

ECR 미러 SG·VPC: 노드는 ECR 엔드포인트로 미러를 당긴다. 노드 역할에 PullOnly 가 있다.

### 2.4 `scripts/mirror-images.sh`

인터넷 있는 곳(노트북·러너)에서 한 번. `aws ecr get-login-password` → 아래 표대로 `docker pull/tag/push`, 차트는 `helm pull oci://… --version` → `helm push`.

| 원본 | ECR |
|---|---|
| `public.ecr.aws/karpenter/controller:1.14.1` | `emr/mirror/karpenter/controller:1.14.1` |
| chart `oci://public.ecr.aws/karpenter/karpenter:1.14.1` | `emr/mirror/karpenter/karpenter:1.14.1` |
| `registry.k8s.io/metrics-server/metrics-server:v0.9.0` + chart | `emr/mirror/metrics-server` |
| `oci://ghcr.io/external-secrets/charts/external-secrets:2.10.0` + image | `emr/mirror/external-secrets` |
| `public.ecr.aws/eks/aws-load-balancer-controller:v3.5.0` + chart | `emr/mirror/aws-load-balancer-controller` |
| `arangodb:3.12` | 이미 있음 |

이미지·차트 태그는 **업스트림 버전 그대로**(IMMUTABLE). 스크립트는 이미 있으면 건너뛴다.

### 2.5 `.github/workflows/chart.yml`

- 액션은 앱 레포 `ci.yml` 과 같은 SHA 핀(checkout `11d5960a…`, configure-aws-credentials `7474bc46…`, amazon-ecr-login `03f1aad4…`).
- `pull_request`·`push main`: `helm lint`, `helm template` ×(values, values-poc, values-gcp-dr), `kubeconform -strict -ignore-missing-schemas -kubernetes-version 1.34.0`(CRD 는 skip), `kubectl kustomize` 없음.
- `push tags chart-v*`: `helm package --version ${tag#chart-v}` → `helm push oci://<ecr>/emr/charts` (OIDC `vars.AWS_GITOPS_ROLE_ARN`). 태그와 `Chart.yaml version` 이 다르면 실패.
- `envs/prod/values.yaml` 의 이미지 태그를 올리는 것은 **앱 레포 CI 의 몫**(나중). 지금은 손으로.

### 2.7 Argo CD 는 EKS Capability(관리형) — 2026-09-04

**자체 호스팅 설계에 구멍이 있었다.** `argocd/*.yaml` 의 git 소스가 `https://github.com/...` 인데
NAT 없는 VPC 에 GitHub 엔드포인트는 없다. PoC 가 ArgoCD 없이 `kubectl apply` 로 검증돼 안 드러났다.
관리형은 AWS 컨트롤 플레인에서 돌며 GitHub 는 CodeConnections, ECR 은 Capability Role IAM 으로
읽고 private 엔드포인트만 있는 클러스터에 access entry 로 들어온다.

gitops 쪽 계약:
- git `repoURL` = `https://codeconnections.<리전>.amazonaws.com/git-http/<계정>/<리전>/<connection-id>/HappyGladDelightedJoy/bitcomputer-gitops.git`
  (테라폼 output `argocd_gitops_repo_url`). ECR 은 스킴 없이 `chart:`.
- `destination.name: in-cluster` — `bootstrap/cluster-in-cluster.yaml` 이 클러스터 ARN 을 그 이름으로 등록.
  `kubernetes.default.svc` 금지.
- `bootstrap/appproject-default.yaml`: `sourceNamespaces: [argocd]`, destinations 는 클러스터 ARN.
- 삭제: `platform/argocd-ecr-credentials/`, `argocd/platform-argocd-ecr-credentials.yaml`,
  `bootstrap/argocd-values.yaml`, `scripts/bootstrap-argocd-ecr-secret.sh`, 미러 argocd·redis·aws-cli.
- 제약: Application·AppProject 는 `argocd` ns, sync timeout 120초 고정(PostSync 적재 Job 4.5분과 충돌 여부 실측),
  Notifications·CMP 없음, `argocd-cm` 일부만, multi-source `$values` 를 CodeConnections 소스에서 받는 것 실측 전.
- 비용 $0.03/h + $0.0015/Application-h ≈ $34/월(Application 9개).

### 2.6 검증 (구현자가 돌린다)

```bash
helm lint charts/bitcomputer -f charts/bitcomputer/values-poc.yaml
helm template t charts/bitcomputer -f charts/bitcomputer/values-poc.yaml > /tmp/poc.yaml
helm template t charts/bitcomputer > /tmp/prod.yaml
helm template t charts/bitcomputer -f charts/bitcomputer/values-gcp-dr.yaml > /tmp/dr.yaml
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/w" ghcr.io/yannh/kubeconform:latest -strict -ignore-missing-schemas -summary /w/...
```
- poc 렌더에 리소스 종류·개수가 `poc/*.yaml` 과 같은지 (`grep -c '^kind:'`, 이미지 목록 diff).
- prod 렌더에 HPA 8개, ExternalSecret 1개, `imagePullPolicy: Always` 없음, `:latest`·`:poc` 없음.
- dr 렌더에 arangodb·xraygraph·llm-gateway 없음, Deployment 2개(spring-boot·frontend), Gateway 없음.
- `platform/**/*.yaml`, `argocd/*.yaml` 도 kubeconform(CRD skip).

---

## 3. 구축 순서 (README 에 그대로)

```
1  infra 00-bootstrap apply            ECR 미러 저장소 · gitops OIDC 역할
2  scripts/mirror-images.sh            인터넷 있는 곳에서
3  infra environments/prod apply       10·15·20·30·40(bastion)      enable_karpenter=false
4  eksctl create cluster -f eksctl/cluster-prod.yaml   (서브넷 id 채운 뒤)
5  infra environments/prod apply       enable_karpenter=true         45
6  envs/prod/values.yaml 에 output 값 · 시크릿 emr-platform/prod/app 을 Secrets Manager 에 손으로
7  CodeConnections 콘솔 승인 · Identity Center → eksctl create capability(argocd-capability.yaml)
   → infra apply enable_argocd_cluster_access=true → (gitops) bootstrap/{cluster-in-cluster,appproject-default,root-app}.yaml
8  chart-v0.1.0 태그 push → ECR 에 차트
9  ALB 생김 → infra apply enable_cloudfront=true alb_arn=…
```

## 4. 이번에 하지 않는 것

테라폼 plan/apply CI, 클러스터 생성 자동화, 앱 CI 가 `envs/prod` 태그를 올리는 것, 로그 수집(Fluent Bit),
xray-storage 의 S3 전환, Redis transit 암호화 실제 활성화(배선만 들어가 있고 기본값은 꺼짐)와
AUTH 배선 자체(다음 PR — 루트 README 'Redis 전송 암호화·AUTH 단계 활성화' 참고), xraygraph
벡터 AQL 수정(별건 칩).
