# bitcomputer-infra

BitComputer EMR의 AWS 인프라를 관리하는 Terraform 저장소다.

- Terraform: AWS 기반 인프라와 서비스 리소스
- eksctl: EKS 클러스터·관리형 노드그룹 및 Argo CD Capability
- bitcomputer-gitops: Kubernetes 리소스와 애플리케이션 배포 설정

애플리케이션 소스 코드는 이 저장소에서 관리하지 않는다.

## 기본 구성

```text
프로젝트    emr-platform
환경        prod / dev
기본 리전   ap-northeast-2
AZ          ap-northeast-2a · ap-northeast-2b · ap-northeast-2c
prod VPC    10.0.0.0/16
Subnet      Private App 3개 · Private Data 3개
Public      Public Subnet 없음
NAT         없음
AWS 연결    S3 Gateway Endpoint · Interface Endpoint
```

CloudFront는 글로벌 서비스다.
CloudFront용 WAF는 `CLOUDFRONT` 스코프로 `us-east-1`에서 관리하며,
사용자 지정 도메인의 CloudFront Viewer용 ACM 인증서도 `us-east-1` 인증서를 사용한다.

이 문서의 실행 기준은 `environments/prod`다.
dev 환경은 별도의 구성과 검증이 필요하다.

## 주요 리소스

| 리소스 | 구성 |
|---|---|
| RDS MySQL | db.t3.medium · gp3 20GiB · Multi-AZ · 자동 백업 7일 |
| ElastiCache Redis | cache.t3.medium · Primary 1개와 Replica 2개 |
| Amazon MQ | RabbitMQ 4.2 · mq.m7g.medium · 3 AZ 클러스터 |
| EFS | Private Data Subnet의 Mount Target |
| S3 | 로그 버킷 · X-ray 데이터 버킷 |
| AWS Backup | 지정된 태그가 있는 EBS 볼륨 선택 |
| Bastion | Amazon Linux 2023 · t3.medium · 암호화된 gp3 20GiB |
| Karpenter 지원 | IAM · Instance Profile · Access Entry · SQS · EventBridge |
| Argo CD 지원 | Capability IAM Role · CodeConnections · 조건부 접근 정책 |
| CloudFront/WAF | Private ALB 준비 후 조건부 생성 |
| 관측(선택) | Datadog AP1 PrivateLink · Metric Streams→Firehose · 로그 필터·경보. 플래그 두 개 기본 false |

Redis는 현재 앱 호환성에 맞춰 전송 암호화와 인증을 사용하지 않는다.
저장 데이터 암호화는 활성화하며, 접근은 전용 Security Group으로 제한한다.
운영 보안 요구사항에 따른 추가 검토가 필요하다.

## 저장소 구조

```text
00-bootstrap/          Terraform State 및 실행 권한 기반
environments/
  prod/                Production 루트 모듈
  dev/                 Development 환경 구성
modules/
  10-network/          VPC · Subnet · Route Table · IGW
  15-vpc-endpoints/    S3 Gateway · Interface Endpoint · Endpoint SG · Datadog PrivateLink(선택)
  20-security/         Data/Bastion SG · Bastion IAM/EKS 접근 · RDS KMS · WAF · 조건부 ACM
  30-data/             RDS · EFS · S3 · ElastiCache · Amazon MQ · AWS Backup
  40-platform/         Bastion · CloudFront/VPC Origin · 선택적 ALB 접근 규칙
  45-karpenter/        Karpenter 지원 AWS 리소스
  47-argocd/           AWS 관리형 Argo CD 지원 AWS 리소스
  50-app/              선택적 S3 소비자의 ServiceAccount별 IRSA
  60-observability/    Metric Streams·Firehose(Datadog AP1) · 로그 메트릭 필터 · 전달 경보 · 빈 시크릿 · 통합 역할
eksctl/                EKS 및 Capability 설정 템플릿. 실행 파일은 handoff 가 렌더한다
scripts/               정적 검증과 운영 스크립트. 일부는 AWS 를 호출한다
                       AWS 없이: validate.py · deploy_contract.py
                       AWS 호출: deploy.py · local_inputs.py · handoff*.py · gitops_values.py · bake_bastion_ami.py
                       Bastion SSM 으로 클러스터를 읽고 쓴다: smoke.py · cluster_bootstrap.py · wait_sync.py · dora.py
deployment/            환경별 배포 계약(JSON)
docs/                  설계·통합·배포 운영 문서
.github/workflows/     infra.yml. PR 검증과 saved-plan 배포
```

숫자 접두사는 Terraform 실행 순서가 아니다.
Terraform은 리소스 참조를 기준으로 의존성을 계산한다.

prod는 하나의 루트 State를 사용한다.
모듈 번호는 State 경계가 아니라 코드 분류다.

`environments/prod/terraform.tfvars.json`, `00-backend.tf`, State, 저장된 plan은
Git에 추가하지 않는다(CI 배포 스크립트가 fresh checkout 을 요구한다).
prod의 `.terraform.lock.hcl`은 버전 관리한다.

prod 입력값은 `deployment/prod.json` 한 곳에만 있다. 단계 플래그와 `alb_arn` 은
배포 스크립트가 만들고, MQ general 로그 그룹 이름은 배포 스크립트가 찾아 넣는다
(둘 다 설정 파일에 쓰면 거부한다). CI 는 `deploy.py` 로, 로컬은 `local_inputs.py` 로
**같은 함수**를 거쳐 Terraform 변수를 만든다 - 손으로 고치는 tfvars 는 없다.

```bash
# 00-backend.tf.example 의 <ACCOUNT_ID> 를 채워 00-backend.tf 로 두고 init 한 뒤
python scripts/local_inputs.py tfvars --environment prod --stage foundation
terraform -chdir=environments/prod plan -out foundation.tfplan
terraform -chdir=environments/prod apply foundation.tfplan
python scripts/local_inputs.py tfvars --environment prod --stage foundation   # 브로커가 로그 그룹을 만들었으면 찾아서 import 를 계획한다
```

| 명령 | 하는 일 |
|---|---|
| `tfvars --stage <단계>` | `environments/<env>/terraform.tfvars.json` 을 쓴다(자동 로드, `-var-file` 불필요). 쓰기 전에 그 단계의 전제를 CI 와 같게 확인한다 - 클러스터 ACTIVE, OIDC, capability, CodeConnections AVAILABLE, ALB. edge 는 `elbv2.k8s.aws/cluster` 태그로 ALB 를 찾는다. MQ general 로그 그룹은 state 의 계약과 `mq_general_log_group` output, CloudWatch 조회로 정한다(아래) |
| `tfvars --stage <단계> --teardown` | 철거용. 전제 확인을 건너뛰고 플래그를 내린다. state 의 단계와 같거나 낮은 단계만 받고, 기록된 MQ import 는 그대로 둔다 |
| `handoff-inputs` | `build/deploy/outputs.json`·`context.json` 을 BOM 없는 UTF-8 로 쓴다. 커밋 안 된 변경이나 추적되지 않은 파일이 있으면 거부한다 |
| `check-cluster-config` | 렌더된 eksctl 파일에 CI 와 같은 검사(REPLACE, 이름·리전, `privateCluster`, 서브넷 3개) 후 `eksctl create cluster --dry-run` |

`-out foundation.tfplan` 처럼 `=` 없이 띄어 쓴다. PowerShell 5.1 은 `-out=foundation.tfplan` 을
`-out=foundation` 과 `.tfplan` 두 인자로 쪼갠다.

MQ general 로그 그룹은 브로커가 만든다. 이름에 브로커 ID 가 들어가 구축마다 달라지므로
커밋된 값으로는 따라갈 수 없다. `tfvars` 와 CI 의 `plan` 은 같은 순서로 이름을 정한다 -
state 의 `deployment_contract` 에 이미 import 가 기록돼 있으면 그 이름을 쓰고, 없으면
`mq_general_log_group` output 이 가리키는 그룹이 CloudWatch 에 실제로 있는지 확인한다.
그래서 브로커를 만든 apply 다음에 `tfvars` 를 한 번 더 돌리면 import 가 계획에 들어간다.
아직 그룹이 없으면 그렇게 말하고 빈 값으로 쓴다 - 몇 분 뒤 다시 돌리면 된다. 한 번 기록된
import 는 조회가 잠깐 그룹을 놓치더라도 유지되고, `--teardown` 은 AWS 에 묻지 않고 기록된
값을 그대로 넘긴다. `deployment/<env>.json` 에 `mq_log_group_name` 을 넣으면 거부한다.

import 는 단계에 매이지 않아 다음 단계 plan 에 그대로 묻어간다 - foundation 을 한 번 더
apply 할 필요는 없다. 이름은 `/aws/amazonmq/broker/b-*/general` 형식만 받는다. 로그 그룹은
`skip_destroy` 라 철거해도 CloudWatch 에 남으므로, 구축마다 옛 그룹이 쌓인다.

`terraform.tfvars`·`*.auto.tfvars`·`*.auto.tfvars.json` 이 루트에 있으면 이름을 나열하고
거부한다. 생성된 `terraform.tfvars.json` 과 함께 로드되어 어느 값이 이겼는지 알 수 없게 된다.
`init -backend=false`(validate.py 방식)로만 초기화된 루트도 거부한다. 빈 로컬 state 를
기준으로 plan 하게 된다.

## Terraform이 직접 만들지 않는 것

| 대상 | 관리 주체 |
|---|---|
| EKS 클러스터·관리형 노드그룹 | eksctl |
| Kubernetes 애드온·ServiceAccount·애플리케이션 | eksctl 또는 GitOps의 지정된 관리 주체 |
| ALB·Listener·Target Group | Kubernetes의 AWS Load Balancer Controller |
| PVC 기반 EBS 볼륨 | EBS CSI Driver |
| Karpenter Controller·NodePool·EC2NodeClass | 별도 Kubernetes 배포 단계 |
| Argo CD Capability | 별도 eksctl 실행 단계 |
| Argo CD Application·AppProject | GitOps |
| GitHub Connection 승인 | 운영자 |
| 인증서 DNS 검증 레코드 등록 | 별도 DNS 관리 절차 |

사용자 지정 도메인이 CloudFront 를 가리키는 레코드는 edge 단계가 만든다. CloudFront 도메인은
배포를 새로 만들 때마다 바뀌므로 구축마다 사람이 옮기면 그 사이 커스텀 도메인이 사라진 배포를
가리킨다. `deployment/<env>.json` 의 `dns_zone_name` 과 `dns_record_name` 을 채우면 그 존을
조회해 CNAME 을 쓰고, 둘 중 하나라도 비면 DNS 를 건드리지 않는다. 존 자체는 여러 환경이 함께
쓰는 자원이라 만들지 않고 조회만 한다. 예전 구축에서 손으로 만든 같은 이름의 레코드는
`allow_overwrite` 로 인수한다.

이 저장소는 `kubernetes`와 `helm` provider를 사용하지 않는다.
AWS 기반 구성과 Kubernetes 배포 단계의 수명주기를 분리한다.

## 단계별 활성화

EKS나 ALB가 아직 없는 초기 환경에서는 해당 리소스에 의존하는 기능을
비활성화한다.

| prod 입력 | 초기 값 | 활성화 조건 |
|---|---|---|
| enable_bastion_cluster_access | false | EKS 생성 후 Bastion 읽기 접근 구성 |
| enable_karpenter | false | EKS와 OIDC Provider 생성 후 |
| enable_argocd_cluster_access | false | Capability와 해당 Access Entry 준비 후 |
| enable_cloudfront | false | Private ALB 및 접근 조건 준비 후 |
| enable_datadog_privatelink | false | 단계 플래그가 아닌 deployment/<env>.json 입력. 클러스터와 무관하게 켠다. 켜기 전 AZ 이름→ID 대응과 실행 주체의 vpce:AllowMultiRegion 확인 |
| enable_observability_pipeline | false | deployment/<env>.json 입력. Datadog API 키 준비 후. foundation 에서 켜도 되고 EKS 로그 필터와 Karpenter 노드 세션 로그 권한은 cluster 단계(enable_karpenter)에서 붙는다 |
| manage_alb_ingress | false | ALB 접근 규칙을 Terraform이 관리하기로 결정한 경우 |

이미 활성화해 적용한 값을 단순히 초기 값으로 되돌리면 관련 리소스의 삭제가
계획될 수 있다. 실제 환경의 값을 유지하고 변경 전 plan을 검토한다.

일반적인 구성 흐름은 다음과 같다.

```text
Terraform Backend 및 실행 권한 준비
→ Network · VPC Endpoint · Security · Bastion · Data
→ eksctl로 EKS와 OIDC Provider 생성
→ Bastion EKS 접근 및 Karpenter AWS 지원 리소스 활성화
→ Argo CD IAM · CodeConnections 준비
→ GitHub 연결 승인 및 Identity Center 준비
→ eksctl로 Argo CD Capability 생성
→ 필요한 클러스터 접근 정책 연결
→ GitOps 및 Kubernetes 컨트롤러 구성
→ 컨트롤러가 Private ALB 생성
→ CloudFront/VPC Origin 및 WAF 활성화
```

Argo CD 지원 모듈을 적용하는 것만으로 Argo CD Capability나 애플리케이션이
설치되는 것은 아니다.

Karpenter 지원 모듈을 적용하는 것만으로 Controller나 자동 확장 노드가
생성되는 것도 아니다.

## 관측 활성화

위 두 관측 플래그를 켜는 순서다. 단계마다 별도 PR·명령이고 사람이 실행한다.
Datadog 콘솔 설정(AWS 통합 등록 등)은 이 저장소의 범위 밖이다.

1. `00-bootstrap` 을 로컬에서 apply 한다([00-bootstrap/README.md '관측 준비'](00-bootstrap/README.md#관측-준비)).
2. 켜기 전에 세 가지를 확인한다.
   - `aws cloudtrail describe-trails --include-shadow-trails`: 관리 이벤트 trail 이 이미 있으면 사본이 두 개가 되어 과금된다
   - `aws ssm describe-document --name SSM-SessionManagerRunShell --region ap-northeast-2`: 문서가 있으면 `import_session_manager_preferences=true`
   - `aws ec2 describe-availability-zones --region ap-northeast-2 --query 'AvailabilityZones[].[ZoneName,ZoneId]'`: AZ 이름→ID 대응
3. `deployment/prod.json` 에 `enable_datadog_privatelink=true` 를 넣는 PR → plan·apply.
   같은 PR 에서 `tests/test_deploy.py` 의 `test_prod_keeps_the_observability_flags_off` 가
   `enable_datadog_privatelink` 를 `True` 로 단언하게 고친다. 커밋된 prod.json 이 false 인지 고정하는
   테스트라 prod.json 만 바꾸면 CI validate 가 실패한다.
4. Datadog 화면의 External ID 를 `datadog_external_id` 로 넣고, `enable_observability_pipeline=true` 와
   `redis_apply_immediately=true` 를 같은 PR 에 커밋 → plan 에서 replication group 변경이
   `log_delivery_configuration`·`apply_immediately` 뿐인지 확인 → apply. 이 PR 에서도
   `test_prod_keeps_the_observability_flags_off` 의 `enable_observability_pipeline` 단언을 `True` 로 고친다.
   다음 PR 에서 `redis_apply_immediately` 키를 지운다.
5. `datadog_secret_name`·`observability_db_secret_name`·`datadog_firehose_secret_arns` 출력이 가리키는
   시크릿에 값을 손으로 넣는다(값이 들어가기 전에는 Firehose 전달 경보가 울린다).
6. 경보 토픽 두 개에 구독을 손으로 만든다. 경보는 같은 리전 토픽으로만 가서 한쪽만 구독하면 다른 쪽 경보는 받는 사람이 없다.
   - 서울(`--region ap-northeast-2`): `observability_alarm_topic_arn` 출력. 서울 Firehose 전달·CloudTrail AccessDenied·EKS audit 403·데이터 경보
   - us-east-1(`--region us-east-1`): 같은 이름 `emr-platform-prod-observability-alarms`
     (`arn:aws:sns:us-east-1:<account-id>:emr-platform-prod-observability-alarms`). CloudFront·WAFV2 지표 Firehose 전달 경보.
     루트 출력이 없으니 `aws sns list-topics --region us-east-1` 로 ARN 을 확인한다
7. 떠 있는 클러스터에서 `eksctl utils update-cluster-logging --config-file build/handoff/cluster-prod.yaml --approve` 를 실행한다.
8. emr `scripts/observability/create-reader.sql` 로 계정을 만든 뒤
   `python scripts/gitops_values.py --gitops-dir ... --pr` 로 otel-db 호스트를 맞춘다.
9. 끄는 plan 은 삭제를 포함하므로 CI `review_actions` 가 거부한다. `local_inputs.py` 로컬 철거 경로로 처리한다.

## Redis 전송 암호화·AUTH 단계 활성화

`modules/30-data` 의 전송 구간 암호화 배선(`redis_transit_encryption_enabled`·
`redis_transit_encryption_mode`)은 기본값이 전부 꺼짐이라 이 배선을 넣는 PR 자체는
prod 동작을 바꾸지 않는다. 실제로 켜는 것은 아래 순서대로 진행하는 별도 PR들이고,
단계마다 사람이 plan 을 검토한 뒤 apply 한다. 순서를 건너뛰면 접속이 끊기거나
평문 채널로 토큰이 흐를 수 있다.

```text
preferred → gitops REDIS_HOST 교체 → auth ROTATE → gitops 토큰 주입 → SET → required
```

**AUTH 배선(3~5단계가 쓰는 `redis_auth_token_secret_name` 등)은 아직 코드에 없다.**
ElastiCache AUTH 토큰을 state·plan에 남기지 않으려면 ephemeral 자원 + write-only
인자(`auth_token_wo`)가 필요한데, 이 저장소가 쓰는 `terraform test` 의
`mock_provider` 는 ephemeral 자원 타입을 아직 지원하지 않는다(Terraform 1.16.2 로
직접 확인: `No ephemeral resource types in mock providers`). 그 상태로 넣으면
`data.tftest.hcl` 의 기존 테스트 14개가 전부 깨진다. 그래서 이번 PR 은 1~2단계
(전송 구간 암호화)까지만 배선하고, 3~5단계(AUTH)는 mock 우회 방법을 정하는 다음
PR 에서 배선과 함께 넣는다.

1. **preferred**: `redis_transit_encryption_enabled=true`, `redis_transit_encryption_mode="preferred"` 를
   커밋해 apply 한다. `apply_immediately` 가 false 면 정비 창(`sun:18:30-19:30 UTC`)까지
   반영이 미뤄지는데 apply 자체는 성공한 것처럼 끝나고 다음 plan 도 깨끗해 보이니
   반영 시각을 직접 확인한다. TLS 용 엔드포인트가 새로 생기고 평문 6379 엔드포인트는
   그대로 남는다.
   - 건너뛰고 바로 required 로 가면: 이 단계가 만드는 TLS 엔드포인트 없이 평문
     엔드포인트가 삭제되어 애플리케이션이 곧바로 접속을 잃는다.
2. **gitops REDIS_HOST 교체**: `envs/prod/values.yaml` 의 `REDIS_HOST` 를 1 단계에서 생긴
   TLS 엔드포인트로 바꾸는 PR. 애플리케이션이 TLS 로 붙는 것을 확인한다.
   - 건너뛰면: 이후 required 전환에서 평문 엔드포인트가 삭제될 때 gitops 가 여전히
     그 엔드포인트를 가리키고 있어 접속이 끊긴다.
3. **auth ROTATE** (다음 PR 이 배선을 넣은 뒤): AUTH 토큰 시크릿(`{"auth_token": "..."}`
   JSON, 손입력)을 먼저 만들고 `ROTATE` 전략으로 apply 한다. AUTH 는 전송 구간
   암호화가 켜져 있으면 충분하고(preferred 로도 된다) required 를 먼저 요구하지
   않는다. AUTH 수정은 provider 가 `ApplyImmediately=true` 를 강제하므로
   `redis_apply_immediately` 값과 무관하게 즉시 반영된다. ROTATE 는 기존 상태(AUTH
   없음)와 새 토큰을 동시에 허용하는 이중 기간을 둔다.
   - 건너뛰고 바로 SET 으로 가면: 아직 토큰을 안 쓰는 기존 연결이 즉시 끊긴다.
4. **gitops 토큰 주입**: 애플리케이션이 그 시크릿에서 토큰을 읽어 Redis 접속에 쓰도록
   gitops 를 바꾸는 PR. 모든 클라이언트가 새 토큰으로 접속하는 것을 확인한다.
   - 건너뛰면: 다음 단계(SET)에서 토큰 없는 연결이 전부 끊긴다.
5. **SET**: 토큰 갱신 전략을 `SET` 으로 바꾸고 **토큰 버전을 반드시 함께 올려서**
   apply 한다. 버전을 그대로 두면 write-only 인자라 provider 가 변경을 감지하지
   못해 apply 가 성공한 것처럼 끝나지만 실제로는 여전히 ROTATE 이중 토큰 상태다.
   - 건너뛰면(ROTATE 로 계속 두면): 이중 토큰 상태가 계속 남아 옛 무인증 경로가
     원칙적으로 계속 열려 있다.
6. **required**: `redis_transit_encryption_mode="required"` 로 apply 한다. 평문 6379
   엔드포인트가 삭제된다 - 되돌리려면 다시 preferred 를 거쳐야 한다.
   - AUTH 단계 전에 여기로 건너뛰면: preferred 단계와 같은 이유로 접속이 끊기고,
     설령 순서를 지키지 않고 여기까지 왔더라도 그 사이 토큰 없는 평문 접속이
     가능했던 구간이 남는다.

## 실행 및 검증

저장소 루트에서 실행한다.

```bash
terraform fmt -check -recursive modules environments/prod
terraform -chdir=environments/prod init
terraform -chdir=environments/prod validate

terraform -chdir=environments/prod plan \
  -lock-timeout=5m \
  -out=/tmp/emr-prod-review.tfplan

terraform -chdir=environments/prod show \
  -no-color /tmp/emr-prod-review.tfplan
```

생성·수정·삭제·교체 대상이 의도한 범위인지 확인한 뒤 적용한다.

```bash
terraform -chdir=environments/prod apply \
  -lock-timeout=5m \
  /tmp/emr-prod-review.tfplan

terraform -chdir=environments/prod plan -lock-timeout=5m
```

적용 후 추가 변경이 없다면 `No changes`가 출력된다.
이는 현재 활성화된 Terraform 구성과 실제 리소스가 일치한다는 의미이며,
애플리케이션 동작이나 비활성화된 기능까지 검증했다는 뜻은 아니다.

## 출력값

`environments/prod/40-outputs.tf`에서 후속 구성에 필요한 값을 제공한다.

- VPC와 Subnet ID
- Bastion Instance ID·Private IP·Role ARN
- 데이터 서비스 주소와 Secrets Manager ARN
- Karpenter Role·Instance Profile·Queue
- Argo CD Role·Connection·Repository URL
- CloudFront·WAF·ACM 식별자와 로그 대상
- GitOps에 옮겨 적을 IRSA·백업 태그·ALB 로그 속성
- CI와 handoff가 읽는 `deployment_contract`
- Datadog 통합 역할 ARN·관측 경보 토픽·손으로 채울 시크릿 이름(관측 플래그가 꺼져 있으면 출력 없음)

출력 이름은 bitcomputer-gitops 계약을 기준으로 한다
(`mq_amqps_endpoint`·`mq_secret_arn`·`logs_bucket`·`xray_bucket`).
- CloudFront와 WAF 식별자

```bash
terraform -chdir=environments/prod output
terraform -chdir=environments/prod output -raw bastion_instance_id
terraform -chdir=environments/prod output -json private_app_subnet_ids
```

비활성화된 리소스의 출력이 `null`이면 출력 목록에 나타나지 않을 수 있다.
비밀번호 원문은 루트 출력으로 제공하지 않는다.

## 네트워크 및 권한 주의사항

Private App Subnet에는 다음 탐색 태그를 사용한다.

```text
kubernetes.io/role/internal-elb = 1
karpenter.sh/discovery = <cluster_name>
```

Karpenter 모듈은 활성화 시 EKS Cluster Security Group에 Discovery Tag를 추가한다.

IGW는 VPC에 부착하지만 Private Route Table에 IGW를 향하는 인터넷 기본 경로는
만들지 않는다. NAT도 없으므로 일반 인터넷 접근을 제공하지 않는다.

Data Security Group은 Private App Subnet CIDR에서 서비스 포트로 들어오는
접근을 허용한다. EKS 생성 전에도 구성할 수 있도록 Cluster SG 참조와 분리한다.

Bastion의 EKS 접근은 EKS 생성 후 별도 플래그로 활성화한다.
IAM의 AWS API 권한과 Kubernetes API 접근 권한은 구분한다.

## 백업과 민감정보

AWS Backup은 현재 계정·리전의 EBS 중 지정된 태그가 있는 볼륨을 선택한다.

```text
Backup = true
```

GitOps의 StorageClass에서 해당 태그를 실제 볼륨에 부여해야 한다.
백업 계획 생성뿐 아니라 대상 선택, 백업 작업 성공 및 복원 가능 여부를
별도로 검증한다.

RDS 자동 백업과 Redis Snapshot은 각 서비스 설정으로 관리한다.

Amazon MQ 비밀번호는 생성 후 Secrets Manager에 저장하지만 Terraform State에도
포함된다. State 저장소와 실행 역할의 접근 권한을 제한한다.

## 삭제 시 주의

전체 삭제를 단순히 `terraform destroy` 한 번으로 처리하지 않는다.

- 데이터 보존, 최종 Snapshot 및 Backup 보관 요구사항을 먼저 확인한다.
- CloudFront와 VPC Origin의 의존성을 해소한 뒤 ALB를 정리한다.
- 컨트롤러가 소유한 ALB는 해당 Kubernetes 리소스와 관리 주체를 통해 정리한다.
- EKS를 조회하는 Terraform 기능은 클러스터가 존재할 때 정리 계획을 검토한다.
- Karpenter 노드와 Kubernetes가 만든 볼륨 등도 별도로 확인한다.
- 공유 VPC·Subnet·Endpoint는 이를 사용하는 리소스 정리 후 삭제한다.
- `prevent_destroy`나 서비스 삭제 보호를 일괄 해제하지 않는다.

구체적인 삭제 순서와 데이터 보존 조치는 실제 배포 상태를 기준으로 결정한다.

### 철거 전에 할 일

- bitcomputer GitOps Deployment 를 0 으로 줄인다(연결 끊긴 채 쓰다 남은 쓰기를 막는다).
- RDS 수동 스냅샷을 하나 남긴다: `aws rds create-db-snapshot --db-instance-identifier
  emr-platform-prod-rds --db-snapshot-identifier emr-platform-prod-rds-preserved-<날짜>`.
- ArangoDB EBS 볼륨과 EFS 를 AWS Backup 온디맨드 작업으로 백업한다(계획을 기다리지
  않는다): `aws backup start-backup-job --backup-vault-name emr-platform-prod --resource-arn
  <볼륨/EFS ARN> --iam-role-arn arn:aws:iam::<계정>:role/emr-platform-prod-backup`.

### 남기는 것

아래는 철거 때 `terraform state rm` 으로 state 에서만 지우고 AWS 에서는 **지우지
않는다.** `prevent_destroy` 가 있는 자원도 있지만, state 에서 빠지면 Terraform 이
더 이상 보지 않으므로 그것만으로는 안전하지 않다 - 콘솔/CLI 로 직접 지우지 않는
것이 원칙이다.

| 자원 | 개수 | 비고 |
|---|---|---|
| 관측 시크릿(Secrets Manager) | 4 | `datadog`, `observability-db`(이상 서울), `datadog-firehose`(서울·us-east-1) |
| 경보 SNS 토픽 | 2 (+구독) | 서울·us-east-1. 이메일 구독은 사람이 수동 확인(Confirm)해 둔 것이라 다시 만들면 확인을 또 받아야 한다 |
| AWS Backup vault + 복구 지점 | 1 | `emr-platform-prod`. ArangoDB EBS·EFS 온디맨드 백업이 여기 쌓인다 |
| RDS 고객관리형 KMS 키 + 별칭 | 1 | `alias/emr-platform-prod-rds`. 모든 RDS 스냅샷이 이 키로 암호화돼 있어 키를 지우면 스냅샷을 못 쓴다 |
| RDS 수동 스냅샷 | - | `*-preserved-*`(철거 전 수동), `*-final-*`(RDS 삭제 시 자동) |

module.security.aws_kms_key.rds · aws_kms_alias.rds, module.data.aws_backup_vault.main
은 이미 60-observability 의 시크릿·토픽과 같은 방식으로 코드에서 데이터소스로
바뀌어 있다(`ac0f402`). 남은 손 작업은 재구축 때 이들을 다시 state 로 들여오는
것뿐이다 - [재구축 시 남긴 자원 인수](#재구축-시-남긴-자원-인수) 참고.

### RDS 는 이렇게 지운다

`module.data.aws_db_instance.main` 은 state 에 `final_snapshot_identifier` 를
넘긴 적이 없고 `deletion_protection = true` 라 `terraform destroy`/state rm 만으로는
지워지지 않는다. 콘솔이나 CLI 로 직접 지운다.

```bash
aws rds modify-db-instance --db-instance-identifier emr-platform-prod-rds \
  --no-deletion-protection --apply-immediately
aws rds wait db-instance-available --db-instance-identifier emr-platform-prod-rds
aws rds delete-db-instance --db-instance-identifier emr-platform-prod-rds \
  --final-db-snapshot-identifier emr-platform-prod-rds-final-<날짜>
terraform state rm module.data.aws_db_instance.main
```

### 재구축 시 남긴 자원 인수

`terraform import` 없이 foundation 을 apply 하면 위 KMS 키·별칭·백업 볼트가
AWS 에 이미 있어 `AlreadyExists` 로 막힌다. `00-backend.tf` 를 두고
`terraform init` 한 뒤, foundation apply 전에 한 번 돌린다.

```bash
python scripts/adopt_kept.py --environment prod --dry-run   # 무엇을 가져올지 먼저 확인
python scripts/adopt_kept.py --environment prod
```

이름(`alias/emr-platform-prod-rds`)과 볼트 이름(`emr-platform-prod`)으로 AWS 를
조회해서, state 에 아직 없는 것만 import 한다. 이미 state 에 있거나(재실행)
AWS 에도 없으면(정말 빈 계정의 첫 구축) 아무것도 하지 않는다.

관측 시크릿·SNS 토픽은 빈 계정에서 시작할 때만 새로 만들면 된다 - [최초
구축 순서](#최초-구축-순서)의 3단계 앞에 있는 절차를 따른다.

## 리소스 소유권

| 구성 | 생성·관리 주체 |
|---|---|
| VPC, Endpoint, SG/IAM/KMS, 데이터 서비스, Bastion, CloudFront | 이 저장소의 Terraform |
| EKS, system 관리형 노드그룹, 기본 서비스 IRSA, 애드온 | 이 저장소의 eksctl 정의 |
| 추가 S3 소비자 IRSA | `modules/50-app`. ServiceAccount·Pod 연결은 GitOps |
| Managed Argo CD Capability | eksctl. Terraform은 역할·CodeConnections·접근 정책만 담당 |
| Deployment, Service, Gateway, PVC, Karpenter NodePool | bitcomputer-gitops의 Argo CD/Helm |
| Internal ALB, Listener, Target Group | GitOps Gateway를 처리하는 AWS Load Balancer Controller |
| ArangoDB용 EBS, EFS Access Point | 각각의 CSI 드라이버가 StorageClass/PVC에 따라 생성 |

PV/PVC는 Kubernetes의 저장소 연결 계층이다. PVC를 사용해도 실제 저장 장치인
EBS/EFS는 필요하다. Terraform은 공유 EFS 파일시스템과 mount target을 만들고,
개별 PVC와 PV는 GitOps/Kubernetes가 관리한다.

## 최초 구축 순서

| 단계 | 작업 |
|---|---|
| 0 | AWS 로그인 및 대상 계정 확인 |
| 1 | 로컬에서 00-bootstrap apply, state 보관, 출력 역할 ARN을 GitHub variables에 등록 |
| 2 | 인터넷이 있는 실행기에서 GitOps mirror-images.sh로 필요한 이미지·chart를 ECR에 반입 |
| 2.5 | 빈 계정의 첫 구축이면 관측 시크릿·SNS 토픽을 만들고, 재구축(철거 뒤 다시 세우는 것)이면 남긴 KMS 키·백업 볼트를 인수한다 - 아래 [빈 계정에서 시작할 때](#빈-계정에서-시작할-때) 참고 |
| 3 | prod foundation apply: Karpenter·Bastion access·Argo CD access·CloudFront 모두 false |
| 4 | VPC·Subnet 출력을 eksctl YAML에 반영하고 EKS·system nodes·IRSA·addons 생성 |
| 5 | prod cluster apply: Karpenter와 Bastion access를 true로 변경 |
| 6 | GitOps values에 runtime 출력 반영, 앱 secret 준비, 앱 이미지와 Helm chart 발행 |
| 7 | CodeConnections 승인·Identity Center 확인 후 managed Argo CD Capability 생성 |
| 8 | prod delivery apply: 기존 true 유지, Argo CD access=true. private 경로에서 cluster 등록·bootstrap 후 sync |
| 9 | Gateway가 만든 Internal ALB 확인 후 prod edge apply: 기존 true 유지, CloudFront=true와 alb_arn 지정 |

EKS·Capability·ALB의 준비 시점이 서로 다르므로 prod apply는 이 순서에서 4회다.
최초 구축이 끝나면 매번 클러스터를 다시 만들지 않는다. 일반 앱 변경은
image → GitOps → Argo CD로, 일반 인프라 변경은 기존 활성화 flag를 유지한
plan/apply로 진행한다. 환경당 하나의 실행과 하나의 state lock을 사용하고,
적용 단계마다 새 plan을 만들어 검토한 그 plan을 apply한다. 실행 중 apply를
자동 취소하거나 `-target`으로 모듈 순서를 강제하지 않는다.

구축을 마친 뒤나 GitOps 변경이 반영된 뒤에는 `wait_sync.py` 로 sync 를 기다린 다음
`smoke.py` 를 돌린다([구축 뒤 확인](docs/terraform-deployment.md#구축-뒤-확인)).

브라우저 쪽 검사(`/`·`/login`·`/api/csrf`)는 `deployment/<env>.json` 의 `dns_record_name`,
즉 커스텀 도메인을 두드린다. 허용 오리진 목록이 그 도메인 하나만 담고 있어 CloudFront
도메인으로 물으면 403 이 돌아온다 - 브라우저는 겪지 않을 실패다. 그 레코드는 edge 단계가
막 만든 것이라 세 번까지 20초 간격으로 다시 시도한 뒤에야 실패로 적는다. 커스텀 도메인이
없는 환경은 예전처럼 CloudFront 도메인을 쓴다.

### 빈 계정에서 시작할 때

60-observability 는 시크릿·SNS 토픽을 만들지 않고 이름으로 읽기만 한다(철거해도
남기려고 `ac0f402` 에서 데이터소스로 바꿨다). 이 이름의 시크릿·토픽이 계정에
하나도 없는 **정말 처음 구축하는 계정**이면, `enable_observability_pipeline` 을
켜기 전에 사람이 먼저 만든다. 재구축(철거 뒤 다시 세우는 것)이면 이 자원들은
철거에서 살아남으므로 이 단계를 건너뛴다.

```bash
# 시크릿 4개: 값은 빈 틀로 만들고 값 자체는 modules/60-observability/README.md
# "플래그를 켠 뒤 손으로 할 일" 절차로 나중에 넣는다.
aws secretsmanager create-secret --region ap-northeast-2 \
  --name emr-platform/prod/datadog --description "Datadog API key for the OpenTelemetry gateway"
aws secretsmanager create-secret --region ap-northeast-2 \
  --name emr-platform/prod/observability-db --description "Read-only MySQL account for the sqlquery receiver"
aws secretsmanager create-secret --region ap-northeast-2 \
  --name emr-platform/prod/datadog-firehose --description "Datadog API key for the metric stream Firehose"
aws secretsmanager create-secret --region us-east-1 \
  --name emr-platform/prod/datadog-firehose --description "Datadog API key for the metric stream Firehose"

# SNS 토픽 2개(리전별) + 이메일 구독. 구독은 받는 사람이 메일로 직접 Confirm 해야
# CloudWatch 경보가 실제로 도착한다.
aws sns create-topic --region ap-northeast-2 --name emr-platform-prod-observability-alarms
aws sns create-topic --region us-east-1 --name emr-platform-prod-observability-alarms
aws sns subscribe --region ap-northeast-2 \
  --topic-arn arn:aws:sns:ap-northeast-2:<계정>:emr-platform-prod-observability-alarms \
  --protocol email --notification-endpoint <운영 메일>
aws sns subscribe --region us-east-1 \
  --topic-arn arn:aws:sns:us-east-1:<계정>:emr-platform-prod-observability-alarms \
  --protocol email --notification-endpoint <운영 메일>
```

RDS KMS 키·백업 볼트는 처음부터 이 저장소의 Terraform 이 만드는 일반 자원이라
빈 계정에서는 손으로 만들 것이 없다 - foundation apply 가 만든다. 재구축에서
이들을 이미 있는 AWS 자원으로 되살리는 절차는 [재구축 시 남긴 자원
인수](#재구축-시-남긴-자원-인수)를 참고한다.

`eksctl privateCluster`의 최초 생성은 인터넷이 있는 실행 영역에서 수행한다.
이후 Kubernetes API는 private이므로 bootstrap 명령에는 Bastion/SSM 또는 내부
runner가 필요하다. Bastion user_data는 SSM Agent만 시작한다. 도구(kubectl ·
helm · eksctl · AWS CLI)는 `00-bootstrap` 의 Image Builder 가 AMI 에 구워 두고,
`deployment/<env>.json` 의 `bastion_ami_id` 로 그 AMI 를 고정한다.

## 정적 검증과 배포 파이프라인

Python 3.9+와 Terraform 1.16.x가 필요하다.

```bash
python scripts/validate.py
```

PATH 대신 `TF_BINARY`에 Terraform 실행 파일 경로를 지정할 수도 있다. 이 스크립트는
fmt, 세 root(00-bootstrap·environments/prod·environments/dev)의 backend 없는
init/validate, dev/prod의 provider 모의 plan 테스트를 실행한다. 실제 AWS 자원
생성이나 계정 대상 plan/apply는 수행하지 않는다.

`.github/workflows/infra.yml`은 main 대상 PR과 push에서 검증을 실행한다. 기본
수동 실행도 검증까지만 한다. saved-plan 배포는 main 수동 실행, 명시적 operation과
`AWS_OPERATIONS_ENABLED=true`가 필요하며 [배포 운영 절차](docs/terraform-deployment.md)를
따른다. 환경별 배포 계약은 `deployment/*.json`에 있고 `scripts/deploy.py`와
`scripts/deploy_contract.py`가 이를 읽는다.

로컬 검증 통과를 실제 AWS 운영 완료로 해석하지 않는다. 엔진 지원·권한·네트워크·
데이터 적재·rollout·백업 복원은 실제 환경에서 확인해야 한다.

## 기존 환경 적용과 철거

이미 apply한 환경이 있다면 통합 문서의 state 주소·SG·클러스터 이름 변경 내역을
먼저 확인한다. 실제 state를 보지 않고 자동 migration을 실행하지 않는다. 이미
존재하는 RDS/MQ 로그 그룹은 `35-log-imports.tf`의 import 입력으로 인수한다.

철거는 VPC Origin이 ALB를 참조하는 상태에서 ALB를 먼저 삭제하지 않도록 순서를
잡는다. CloudFront distribution과 VPC Origin을 먼저 해제하고, controller가 살아
있을 때 Gateway/ALB와 Karpenter NodeClaim을 정리한다. 클러스터에 의존하는
Terraform access/tag 자원도 클러스터 삭제 전에 정리한다. 데이터 보존·삭제 보호와
최종 snapshot 정책을 확인한 뒤 클러스터와 기반 자원을 정리한다.

관측 로그 소스(Flow Logs·CloudTrail·Redis slow-log·세션 로그)는 enable_observability_pipeline 하나로 켠다 - 절차는 '관측 활성화'.
