# data 브랜치 통합과 Terraform 보완 설계

기준: `feat/dev-layers`의 `79d4223`, `feature/terraform-data`의 `98cd1192`.
PR의 대상은 `feat/dev-layers`다. 다른 기존 브랜치와 AWS 실행 환경은 변경하지 않는다.

## 이식 원칙

`03-data`라는 별도 state를 추가하지 않고 `modules/30-data`를 dev/prod 루트가 호출한다.
`10-rds.tf`처럼 번호와 역할로 파일을 나누고, 입력은 `variables.tf`, 출력은
`outputs.tf`로 유지한다. 기존 `main` 리소스 주소와 DB·버킷·브로커·Vault 이름은 유지한다.
SG와 RDS KMS는 계속 `20-security`가 만들고, 데이터 모듈은 출력값을 전달받는다.

| data 브랜치 내용 | 통합 방식 |
|---|---|
| RDS 로그 보관·FILE 출력·백업/정비 시간 | 유효한 설정을 옮기고 DB/KMS 이름과 계정은 유지 |
| EFS 재접근 시 Standard 복귀·삭제 방지 | `AFTER_1_ACCESS`, `prevent_destroy`; subnet ID와 서비스별 SG 사용 |
| S3 계층 이동·이전 버전·미완료 업로드 정리 | 입력값으로 노출; 기존 보관 기간 기본값은 유지하고 원본 data 정책 예시 제공 |
| Redis 스냅샷/정비 시간 | 변수와 리소스에 연결; 현재 앱의 평문 Redis 계약 유지 |
| MQ 로그 보관 | AWS가 생성한 실제 로그 그룹을 import한 뒤 관리; 이름을 추측해서 생성하지 않음 |
| Backup 시간·태그·복원 권한 | 명시 ARN 대상과 태그 EBS 대상을 분리하고 별도 복원 역할 제공 |
| 깨진 참조·중복 변수·공유 SG·중복 KMS | 이식하지 않고 기존 인터페이스로 교정 |
| 주석 처리된 EFS Access Point·Redis IAM auth | 구현으로 간주하지 않음; CSI 소유권과 앱 연결 방식에 맞춤 |

## 추가한 Terraform

1. dev 루트에 prod와 같은 모듈 연결·출력·단계별 스위치를 추가했다.
2. `40-platform`에 private S3 도구 버킷, Bastion의 지정 객체 읽기 권한,
   SHA-256 검증을 거치는 SSM 설치 문서/선택 association을 추가했다.
   인터넷이 있는 곳에서 번들을 업로드한 다음 설치 설정을 켠다.
3. `50-app`에 선택한 namespace/ServiceAccount와 S3 prefix에 한정된 IRSA를 추가했다.
   현재 GitOps의 X-ray 경로는 이미지/EFS이므로 기본값은 빈 map이다.
4. CloudFront v2→S3, WAF→CloudWatch 연결과 ALB 로그용 S3 정책을 추가했다.
   ALB 설정 자체는 GitOps LBC가 소유하므로 Terraform이 ALB를 중복 관리하지 않는다.
5. 데이터 서비스의 선택 CloudWatch 경보와 알림 대상 ARN 입력을 추가했다.
6. Terraform validation 및 provider-mocked plan을 PR에서 실행하는 CI를 추가했다.
   실제 AWS plan/apply와 앱 CI/CD는 이 PR에서 실행하지 않는다.

## 소유권과 배포 순서

foundation → eksctl cluster → cluster-dependent Terraform → managed Argo CD
capability → GitOps bootstrap → ALB → CloudFront 순서를 유지한다.
`enable_app_s3_access`도 클러스터 생성 이후에만 켠다. MQ 로그 그룹 import는 브로커
생성 이후 별도 plan에서 실행한다. Secrets 값, CodeConnections 승인, DNS 검증,
Kubernetes 리소스, Argo CD capability, EKS 생성은 각각 기존 소유 도구가 처리한다.

배포 전 실제 state 기반 plan으로 교체 여부를 검토해야 한다. 이 작업의 검증은
AWS 자격증명을 사용하지 않는 스키마 검사와 mock plan이며 실제 배포 검증을 대신하지 않는다.


## 실제로 달라지는 기본 설정

| 항목 | 이전 dev-layers | 이 PR |
|---|---|---|
| prod 토폴로지 | RDS Multi-AZ, Redis 2노드, MQ 3 AZ | 유지 |
| dev | provider/변수만 존재 | 8개 모듈 연결. RDS Single-AZ, Redis 1노드, MQ SINGLE_INSTANCE |
| RDS | 로그 export만 설정 | FILE 출력, CloudWatch 30일, 명시 백업/정비 창, snapshot 태그 복사 |
| EFS | 미접근 30일 후 IA | 유지 + 재접근 시 Standard 복귀 |
| 로그 S3 | 버전 관리 없음, 90일 만료 | 버전 관리 활성화, IA 30일, 최신/이전 버전 90/30일, 미완료 업로드 7일 |
| X-ray S3 | 이전 버전 30일 만료 | 유지 + IA 60일, 미완료 업로드 7일. 최신 객체 만료 없음 |
| AWS Backup | 일일 7일, 명시 ARN과 태그 혼합 | 7일 유지. RDS/EFS와 EBS 선택 분리, 시간·태그 입력, 별도 복원 역할 |
| 데이터 삭제 | 자원별 기존 보호 | RDS/EFS/MQ/로그·X-ray 버킷/Vault에 prevent_destroy 추가 |
| Bastion | SSM 접속만 준비 | 도구 버킷/SSM 설치 문서. 번들 key·SHA 입력 시 설치 |
| WAF | 규칙만 있음 | 기본 CloudWatch 요청 로그 30일. Authorization/Cookie/query string 가림 |
| CloudFront | 요청 로그 없음 | edge 단계에서 v2→S3. Cookie/query 필드는 수집하지 않음 |

`prevent_destroy`는 dev에도 적용한다. 의도적인 철거에는 보호 설정을 변경하는 별도
코드 검토가 필요하며 DB 삭제 보호·최종 snapshot·버킷/Vault 내용 보존도 각각 적용된다.
RDS의 저장 암호화 CMK는 `20-security`의 기존 키다. RDS 관리형 password secret은
기존 AWS 관리형 키 사용을 유지한다. data 브랜치의 별도 KMS를 복제하지 않았다.
MQ 비밀번호는 random_password → Secrets Manager로 전달되며 Terraform state에
포함된다. backend의 접근 통제와 암호화가 필요하다.

원본 data 브랜치의 장기 보관 정책을 적용하려면 환경의 tfvars에서 다음을 설정한다.
이 값은 코드로 지원하지만 현재 prod 기본값을 자동으로 바꾸지는 않는다.

```hcl
logs_ia_transition_days = 30
logs_glacier_transition_days = 90
logs_expiration_days = 365
logs_noncurrent_expiration_days = 30
xray_ia_transition_days = 60
xray_noncurrent_expiration_days = 90
backup_retention_days = 30
```

## 기존 로그 그룹 인수

새 RDS는 Terraform이 error/slowquery 그룹을 사전 생성한다. 이미 배포된 RDS는
CloudWatch에 그룹이 존재하는지 확인한 후 **존재하는 유형만** tfvars에 넣는다.

```hcl
existing_rds_log_types = ["error", "slowquery"]
```

`35-log-imports.tf`가 해당 그룹을 `module.data.aws_cloudwatch_log_group.rds[...]`로
import한다. 존재하지 않는 그룹을 이 목록에 넣으면 import가 실패한다.

MQ 그룹은 broker ID가 들어가므로 최초 foundation apply가 끝난 뒤 다음 output을 읽는다.

```bash
terraform -chdir=environments/prod output -raw mq_general_log_group
```

그 문자열을 `mq_log_group_name`에 넣고 다음 plan을 만든다. 루트의 import가 기존
그룹을 인수한 뒤 30일 retention을 설정한다. 이 단계를 하지 않으면 MQ 로그는
서비스가 정한 기존 보관 기간을 유지한다. `skip_destroy=true`로 Terraform에서
관리를 해제해도 서비스 로그를 삭제하지 않는다.

## NAT 없는 Bastion 도구 설치

> 이 번들 경로는 Bastion AMI로 대체되어 삭제됐다(`bastion_tools_bucket` output과 `bastion_tools_bundle` 변수가 더는 없다). [Bastion AMI](../00-bootstrap/README.md#bastion-ami)를 따른다.

인터넷이 있는 **Linux x86_64 실행기**에서 검증한 kubectl/Helm/eksctl 바이너리와
압축 해제한 공식 AWS CLI v2 `aws/` 디렉터리를 한 tar.gz로 만든다. kubectl 버전은
클러스터 지원 범위에 맞춘다. AWS CLI 설치 파일까지 포함하므로 Bastion에서
패키지 저장소나 GitHub에 접속할 필요가 없다.

```text
bundle/
  kubectl
  helm
  eksctl
  aws/install
  aws/dist/...
  manifests/       필요하면 외부에서 준비한 비밀값 없는 GitOps bootstrap manifest
```

```bash
tar -C bundle -czf tools-v1.tar.gz kubectl helm eksctl aws
sha256sum tools-v1.tar.gz
terraform -chdir=environments/prod output -raw bastion_tools_bucket
# 위 output의 버킷으로, 인터넷 실행기의 업로드 권한을 사용한다.
aws s3 cp tools-v1.tar.gz s3://BUCKET_FROM_OUTPUT/bastion/tools-v1.tar.gz --region ap-northeast-2
```

manifest도 반입할 경우 tar 명령의 파일 목록에 `manifests`를 추가한다.
실제 key와 SHA를 `bastion_tools_bundle = { key = "bastion/tools-v1.tar.gz", sha256 = "..." }`에
넣는다. Terraform은 Bastion 역할에 그 객체 하나의 GetObject만 부여하고 SSM association을
생성한다. SSM Agent는 S3 Gateway Endpoint로 내려받고 SHA 검증 → 압축 해제 → 설치 →
버전 확인 순서로 실행한다. 설치 실패는 association 성공 대기에서 실패로 반환된다.
새 key/해시를 배포하면 association 입력이 바뀌어 재실행된다. SSM 설치는 AWS 자원을
apply하는 시점에 일어나며 이 PR의 mock test가 실제 인스턴스에 설치한 것은 아니다.

## S3 소비자가 생길 때의 GitOps 연결

검토한 GitOps `feat/helm-chart`의 `d888670f`는 가중치를 이미지에서 복사하고
X-ray 파일은 EFS PVC에 둔다. 앱 `feat/certificate-async-job`의 `0616e61d`도 이
경로의 S3 전환이 완료된 상태가 아니다. 따라서 기본 역할 map은 비어 있다.

S3 다운로드 Job을 추가할 경우 다음처럼 필요한 ServiceAccount를 명시한다.

```hcl
enable_app_s3_access = true # EKS/OIDC 생성 이후
workload_s3_access = {
  corpus = {
    namespace = "bitcomputer"
    service_account = "corpus-reader"
    read_prefixes = ["corpus/", "models/"]
  }
}
```

`s3_service_accounts` output의 `role_arn`을 GitOps ServiceAccount의
`eks.amazonaws.com/role-arn` annotation에 넣고, NAT 없는 STS 호출을 위해
`eks.amazonaws.com/sts-regional-endpoints: "true"`도 지정한다. 해당 Pod/Job의
`serviceAccountName`을 맞춘다. 버킷 이름은 `xray_bucket` output으로 전달한다.
쓰기 소비자는 `write_prefixes`를 명시한다. 기본으로 DeleteObject나 버킷 전체 목록
권한을 주지 않으며, `models/` 권한으로 `models-private/` 목록을 열람할 수 없다.
Kubernetes SA와 실제 S3 SDK 호출은 GitOps/앱에서 별도 구현해야 한다.

## ALB 로그와 백업 태그 인계

현재 GitOps `charts/bitcomputer/templates/gateway.yaml`의 `alb-config`
LoadBalancerConfiguration에 아래 속성을 추가한다. 버킷 값은
`alb_access_log_attributes` output으로 채운다. `scripts/handoff.py`가 명시적으로 지정한
GitOps checkout에 이 값을 채우고 실제 차트 소비 입력까지 패치한다. 이 코딩 작업에서는
GitOps 원본 저장소를 변경하지 않았다. ALB를 Terraform으로 가져오면 LBC와 관리가 충돌한다.

```yaml
spec:
  loadBalancerAttributes:
    - key: access_logs.s3.enabled
      value: "true"
    - key: access_logs.s3.bucket
      value: "BUCKET_FROM_OUTPUT"
    - key: access_logs.s3.prefix
      value: "alb"
```

S3에는 ALB의 `alb/AWSLogs/<account>/` 경로와 CloudFront v2의
`AWSLogs/<account>/CloudFront/` 경로가 분리된다. WAF는 `aws-waf-logs-<prefix>`
CloudWatch 그룹(us-east-1)에 저장한다. 앱 stdout이 이 S3 버킷으로 자동 수집되지는 않는다.

prod EBS 선택은 기존 `Backup=true`, 새 dev는 `Backup=dev`다. 각 환경의
`backup_selection_tag` output을 StorageClass의 `tagSpecification_1`에 맞춘다.
기존 볼륨에는 StorageClass 변경이 소급되지 않으므로 필요 시 기존 볼륨 태그를 별도로
확인한다. 실제 백업 작업 완료와 복원 리허설은 배포 후 수행한다. `restore_role_arn`을
AWS Backup 복원에 사용하며 실행자에게는 해당 역할의 iam:PassRole 권한이 필요하다.

## 아직 배포 도구/운영에서 연결할 것

| 항목 | 남은 작업과 위치 |
|---|---|
| EKS와 managed Argo CD | handoff가 dev/prod eksctl 값을 생성. 명시적 Identity Center 설정, CodeConnections 승인과 실제 eksctl 실행은 운영자 작업 |
| GitOps | handoff가 환경별 values/roots, ALB 로그·백업 태그 소비 템플릿을 패치. 차트 게시/선택, PR 검토·bootstrap·S3 사용 시 SA/Job은 별도 |
| 앱 S3 전환 | EFS/이미지 경로를 S3 SDK 경로로 바꾸는 앱/Job 작업. IAM 생성만으로 전환되지 않음 |
| 관측 | RDS 경보는 enable_data_alarms=true와 SNS ARN으로 활성화. observability output=true면 handoff가 eksctl addon과 system node CloudWatch policy를 함께 생성; 실제 적용·수집 확인 필요 |
| 기존 자원 | RDS/MQ 로그 import 입력, 실제 state 기반 교체/권한 검토, 데이터 백업·복원 검증 |
| 배포 자동화 | main-only plan/선택 saved-plan apply/current-state export와 whitelist handoff·선택 GitOps App PR 구현. feat/dev-layers 통합만으로 활성화되지 않으며 별도 main 승격·bootstrap Variables·선택 App 설정 필요. eksctl/kubectl은 수동 |

따라서 데이터와 환경 연결에 필요한 Terraform은 이 PR에 작성했지만, 이를 실제 AWS에
적용하고 외부 소유 설정까지 연결한 운영 완료 상태는 아니다.

배포 활성화와 `foundation → cluster → delivery → edge`, output 산출물, 재시도 명령은
[배포 runbook](terraform-deployment.md)을 따른다. apply 후 PR 전달만 실패했다면
`action=export`로 현재 state를 읽는다. 같은 binary plan을 재apply하지 않는다.
GitOps chart 0.1.0이 아직 게시되지 않았다면 패치된 첫 버전을 게시하고, 이미 게시됐다면
새 chart version/tag 게시 후 대상 Application revision을 명시적으로 갱신한다.
이미지 태그와 chart version은 handoff가 자동으로 바꾸지 않는다.

## 검증과 근거

PR 작성 전 로컬 검증 결과: 3개 루트의 init/validate, 23개 mock plan(dev 1 / prod 22),
YAML 3개 문법 검사와 git diff 공백 검사가 통과했다. 독립 리뷰의 SSM 경로 P1와
S3 목록 범위 P2를 수정하고 회귀 검증했으며, 재검토에서 잔여 P1/P2는 없었다.

`python scripts/validate.py`: bootstrap/dev/prod의 backend 없는 init/validate와
dev/prod provider-mocked plan 실행. source branch에서 기존 주소·이름 유지 여부와
Git diff 공백 오류를 확인하고 독립 코드 리뷰를 진행한다. SSM 새 경로와 S3 목록 범위는
실패를 재현한 회귀 테스트를 포함한다. 실제 AWS plan/apply는 실행하지 않는다.

- [data 원본](https://github.com/HappyGladDelightedJoy/bitcomputer-infra/tree/98cd1192a53d84f2f40268568a28794f1a9b75e6/modules/30-data)
- [통합 기준](https://github.com/HappyGladDelightedJoy/bitcomputer-infra/tree/79d4223c8871b504285c91dc498d948e592efb49)
- [CloudFront v2 로그와 리전](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/standard-logging.html)
- [WAF CloudWatch 로그 요구사항](https://docs.aws.amazon.com/waf/latest/developerguide/logging-cw-logs.html)
- [SSM downloadContent](https://docs.aws.amazon.com/systems-manager/latest/userguide/documents-command-ssm-plugin-reference.html#aws-downloadContent)
- [MQ 실제 로그 경로](https://docs.aws.amazon.com/amazon-mq/latest/developer-guide/troubleshooting-action-required-codes-invalid-assumerole.html)
- [AWS Backup 대상 조건](https://docs.aws.amazon.com/aws-backup/latest/APIReference/API_BackupSelection.html)
- [LBC LoadBalancerConfiguration](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/guide/gateway/loadbalancerconfig/#loadbalancerattributes)
