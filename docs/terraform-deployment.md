# Terraform 배포와 출력 전달 운영 절차

배포 엔진은 PR #13에서 추가한 saved-plan 구현을 `infra.yml`로 통합했다.
main 대상 PR, main/선택 feature push, 기본 `operation=validate`는 AWS 없이 검사한다.
실제 plan/apply/export는 main의 명시적 수동 실행, `AWS_OPERATIONS_ENABLED=true`,
운영자 설정이 모두 필요하다. 이 변경에서는 AWS 실행이나 변수/secret 등록을 하지 않았다.
기존 main-only OIDC trust와 repository-ID subject customization을 유지하며 GitHub
Environment를 붙이지 않는다. 전체 네 workflow의 계약은 [CI 안내](ci-branch-validation.md)에 있다.

중복 ad-hoc dev plan/apply는 제거했고 아래 saved-plan 경로만 사용한다.
`create-cluster`/`create-capability`는 enabled manual main의 명시적 dev 환경에 한해
기존 dev eksctl config로 실행할 수 있으며 전체 `confirm_commit` SHA가 필요하다.
prod는 아래 handoff 생성 config의 수동 절차를 유지한다.

## 최초 활성화

1. 운영자가 `00-bootstrap`을 로컬 state로 apply하고 state를 안전하게 보관한다.
   기존 private S3 state bucket과 Terraform 실행 역할을 먼저 준비한다.
2. bootstrap outputs에서 다음 **repository Variables**를 등록한다.

   | 이름 | 값 |
   | --- | --- |
   | `AWS_ROLE_ARN` | 기존 main-only Terraform 실행 역할 ARN |
   | `AWS_ACCOUNT_ID` | 검증할 12자리 계정 ID |
   | `TF_STATE_BUCKET` | 기존 private bootstrap state/plan bucket |
   | `TF_STATE_REGION` | bucket 리전, 현재 `ap-northeast-2` |
   | `AWS_OPERATIONS_ENABLED` | 실제 실행을 별도 승인할 때만 문자열 `true` |
   | `DEPLOY_APPROVERS` | apply 승인 자격이 있는 GitHub 로그인, 쉼표 구분. 요청자 본인은 제외된다 |
   | `APPROVAL_TIMEOUT_MINUTES` | 승인 대기 시간(분). 생략하면 60 |

3. 기존 state가 있으면 운영자가 백업·lineage·계정·VPC·자원 주소를 검토하고 필요한
   migration/import를 명시적으로 수행한다. CI는 자동 migration을 하지 않는다.
   backend key는 `dev/main/terraform.tfstate`, `prod/main/terraform.tfstate`로 고정한다.
   조회 권한 오류를 빈 state로 간주하지 않는다.
4. main에 승격할 `deployment/dev.json`, `deployment/prod.json`의 일반 입력을 검토한다.
   기존 tfvars example의 일반 입력을 담았고 생략된 값은 Terraform 기본값을 사용한다.
   네 단계 flag와 `alb_arn`, `mq_log_group_name`은 배포 스크립트가 정하므로 이 JSON으로
   덮어쓸 수 없다.
5. Terraform 1.16.0, Python 3.9+, PyYAML 6.0.3, EKS capability API를 지원하는 AWS CLI v2와
   gh가 필요하다. 검토한 Ubuntu 24.04 runner에는 AWS CLI 2.36.29와 gh 2.98.0이 있었다.
   역할 session은 기존 제한인 3,600초, job timeout은 60분이다. 초과 작업은 별도 운영 검토가 필요하다.

## 단계와 사람의 작업

모든 단계는 `plan → 비공개 전체 plan 검토 → run/attempt를 지정한 apply → handoff`로 진행한다.
handoff artifact를 검토한 사람이 GitOps PR을 작성·검토·병합한다.

| 단계 | Terraform이 누적 활성화하는 항목 | 사람이 준비할 것 / 다음 동작 |
| --- | --- | --- |
| foundation | VPC·데이터·기본 IAM, 네 단계 flag는 false | bootstrap/state 확인 → 외부 이미지·차트 ECR 미러 → 생성된 eksctl config로 EKS 생성 |
| cluster | Karpenter, Bastion cluster access | EKS ACTIVE, VPC·ARN·OIDC/STS 일치 → CodeConnections 승인, Identity Center와 Argo CD capability 생성 |
| delivery | Argo CD cluster access | capability ACTIVE·역할·access entry, CodeConnections AVAILABLE → GitOps PR 검토/게시·세 bootstrap manifest 수동 적용 |
| edge | CloudFront | LBC가 만든 ACTIVE internal application ALB의 ARN·계정·리전·VPC 확인 |

낮은 단계로 회귀하거나 삭제/교체가 포함된 plan은 거부한다. 기존·부분 적용 state에
새 contract가 없어도 삭제/교체 보호를 유지한다. 부분 apply 실패 시 state를 지우거나
단계를 낮추지 말고 상태를 조사한 뒤 새 plan을 검토한다. `enable_app_s3_access`는
EKS/OIDC 생성 이후에만 켠다.
`enable_datadog_privatelink`·`enable_observability_pipeline` 은 단계 플래그가 아니라 `deployment/<env>.json` 입력이라
stage 가 덮어쓰지 않는다. EKS 로그 그룹 필터와 Karpenter 노드 역할의 세션 로그 쓰기 정책은 cluster 단계(enable_karpenter)부터 계획된다.
켠 뒤 datadog·datadog-firehose(서울·us-east-1)·observability-db 시크릿 값을 손으로 넣는다. 값이 들어가기 전에는
Firehose 전달 경보가 울린다. 켠 뒤 false 로 되돌리는 plan 은 삭제를 포함하므로 CI 가 거부한다.
Secrets Manager의 실제 값은 운영자가 처리한다. MQ 로그 import는 배포 스크립트가 state와
CloudWatch에서 이름을 찾아 다음 plan에 넣는다.

## plan과 저장된 plan의 apply

GitHub의 **Infra CI and operations → Run workflow → main**에서 실행한다. plan은 stage를
`foundation`, `cluster`, `delivery`, `edge` 중 하나로 입력한다. apply/export는 stage를 비운다.
plan의 saved run selectors도 비운다. ALB는 edge plan에서만 입력하며 기존 edge state의
ALB를 유지할 때는 비워둘 수 있다.

```sh
gh workflow run infra.yml --ref main \
  -f operation=plan -f environment=prod -f stage=foundation
```

성공한 plan summary에는 자원 주소/action과 private S3 전체 review 경로만 나온다.
운영자 AWS identity로 전체 내용을 받아 검토한 뒤 **정확한 run ID와 attempt**를 선택한다.

```sh
aws s3 cp "s3://STATE_BUCKET/pipeline/prod/123/1/review.txt" ./review.txt
gh workflow run infra.yml --ref main \
  -f operation=apply -f environment=prod -f plan_run_id=123 -f plan_run_attempt=1 \
  -f confirm_commit=FULL_40_CHARACTER_MAIN_SHA
```

전체 현재 main SHA를 confirm_commit에 입력한 apply dispatch는 **요청**이다. 승인은
따로 받는다.

### apply 승인 게이트

apply dispatch 는 `approval` 잡을 먼저 지난다. 이 잡은 이슈를 하나 열고 `DEPLOY_APPROVERS`
에 있는 **다른 사람** 이 `approve` 라고 코멘트할 때까지 기다린다. `deny` 면 즉시 멈추고,
`APPROVAL_TIMEOUT_MINUTES`(기본 60) 안에 아무도 답하지 않아도 멈춘다. 결정과 그 이유는
이슈에 남아 감사 기록이 된다.

- **요청자는 자기 apply 를 승인할 수 없다.** 승인자 목록에 요청자만 있으면 잡이 시작 전에
  실패한다. 2인 규칙이 이 게이트의 전부다.
- **승인 잡은 클라우드 자격증명을 갖지 않는다.** `permissions` 는 `issues: write` 뿐이고
  plan 내용을 읽지 않는다. 승인자는 이슈에 링크된 plan 실행을 열어 그 실행이 이미 출력한
  주소·동작 목록을 본다. 그 목록 밖의 것은 비공개 plan 저장소를 벗어나지 않는다.
- `plan`·`export` 는 이 게이트를 지나지 않는다. `deploy` 잡의 조건이 두 방향을 모두 적어
  건너뛴 게이트가 승인을 대신하지 못하게 한다.

GitHub Environment 의 required reviewers 가 원래 이 일을 하는 기능이지만, 비공개 저장소에서
deployment protection rule 은 유료 플랜이 필요하다. 플랜을 올리면 이 잡을 Environment 로
바꿀 수 있다 - 그때는 `deploy` 잡에 `environment:` 를 붙이는 순간 OIDC `sub` 가
`environment:<이름>` 으로 바뀌므로 `00-bootstrap` 의 신뢰 정책에 그 형식을 먼저 넣어야 한다.

이전 terraform-deploy.yml plan은 workflow provenance가 다르므로 새 infra.yml plan을 만든다. stage와 ALB는 저장된 binary plan이 결정한다. 원본 plan은
동일 저장소/workflow의 성공한 main workflow_dispatch여야 하고 apply와 **source SHA가
같아야** 한다. main이 이동했으면 새 plan을 만든다. apply 경로에는 re-plan이 없다.

CI CLI는 다음과 같다. `--check-only`는 외부 호출 없이 입력을 검증한다.

```sh
python scripts/deploy.py plan --environment prod --stage foundation
python scripts/deploy.py apply --environment prod --plan-run-id 123 --plan-run-attempt 1
```

`AWS_ACCOUNT_ID`, `TF_STATE_BUCKET`, `TF_STATE_REGION`, `GITHUB_REPOSITORY`, `GITHUB_REF`,
`GITHUB_SHA`, `GITHUB_RUN_ID`, `GITHUB_RUN_ATTEMPT`, `GH_TOKEN`과 단기 AWS credentials가 필요하다.
`AWS_ROLE_ARN`은 workflow가 소비한다. 초기화된 개발 checkout은 쓰지 않는다. 선택 root의
기존 `.terraform`, backend, local state, tfvars는 거부하며 항상 fresh CI checkout을 사용한다.

## 비밀값 없는 handoff와 GitOps 패치

apply/export가 로컬에 쓰는 `build/deploy/outputs.json`은 **raw Terraform output**이므로
GitHub artifact나 커밋에 넣지 않는다. `build/deploy/context.json`에는 environment, stage,
account_id, region, cluster_name, project_name, source_sha, plan_run_id 8개 값이 담긴다.

```sh
python -m pip install -r requirements-ci.txt
python scripts/handoff.py --outputs build/deploy/outputs.json \
  --context build/deploy/context.json --out build/handoff
```

GitHub artifact `handoff-{environment}-{run_id}-{attempt}`는 다음 파일만 개별 업로드한다.

| 파일 | 용도 |
| --- | --- |
| `build/handoff/outputs.json` | renderer가 타입·계정·리전·필드를 검증한 **whitelist** 값만 포함. raw 출력과 다른 파일 |
| `provenance.json` | saved-plan-apply 또는 current-state-export의 출처 |
| `cluster-dev.yaml` / `cluster-prod.yaml` | VPC와 순서가 고정된 서울 a/b/c subnet 3개, 해당 계정/클러스터 IAM을 채운 eksctl 입력 |
| `values-infra.yaml` | hostname, secret ARN, EFS, ECR, ALB logs, backup tag 등의 인프라 전용 values 조각 |
| `requirements.json` | 빠진 Identity Center/역할/checkout, 차트 게시와 앱 이미지 승격 등 미완료 작업 |
| `argocd-capability.yaml` | Identity Center 설정을 명시했을 때만 생성 |

`enable_cloudwatch_observability=true` output이면 eksctl observability addon과 system node
CloudWatch policy를 함께 넣는다. false면 둘 다 추가하지 않는다. 기존 문서의 실제 사람
Identity Center UUID를 복사하지 않는다. `deployment/handoff.json.example`을 참고하여
`deployment/handoff-prod.json` 또는 `deployment/handoff-dev.json`에 instance ARN/region/admin
ID/type과 선택적 llm gateway role을 명시하거나 CLI `--settings PATH`로 전달한다.
workflow는 선택한 환경의 파일만 읽으며 공용 `deployment/handoff.json`은 읽지 않는다.
수동 `llm_gateway_role_arn`에는 `llm_gateway_role_binding`의 `environment`와 `cluster_name`을
함께 적어야 한다. 예시의 prod 바인딩은 dev 파일에서 실제 dev 값으로 바꾼다. ARN 계정과
바인딩이 현재 context와 다르거나 바인딩이 없으면 AWS 조회와 렌더링 전에 거부한다.
역할 이름에서 환경을 추측하지 않으며 운영자가 실제 해당 클러스터 OIDC trust를 확인한다.
환경 파일이나 수동 역할이 없으면 해당 클러스터의 CloudFormation lookup을 계속 사용한다.
잘못되거나 REPLACE 값이면 실패한다.
설정이 없으면 capability 파일을 만들지 않고 필요한 입력을 requirements에 남긴다.

cluster 이후 workflow는 Kubernetes API에 접속하지 않고 다음 CloudFormation 출력만
조회해 llm gateway 역할을 찾는다. 조회 권한/stack/출력이 없거나 계정이 다르면 명시적
수동 설정 요구사항을 남긴다. 기존 Terraform role의 권한은 이 작업에서 넓히지 않았다.

```sh
aws cloudformation describe-stacks \
  --stack-name eksctl-emr-platform-prod-addon-iamserviceaccount-bitcomputer-llm-gateway \
  --region ap-northeast-2 \
  --query 'Stacks[0].Outputs[?OutputKey==`Role1`].OutputValue' --output text
```

[eksctl 공식 output 정의](https://github.com/eksctl-io/eksctl/blob/main/pkg/cfn/outputs/api.go)의
`Role1` output은 역할 ARN이다. ARN의 계정이 배포 context와 같은지 확인한다.
Foundation에는 Karpenter/llm 역할이 없으므로 유효한 eksctl/values 조각만 먼저 생성하며
GitOps overlay는 cluster apply와 llm 역할 확인 뒤에 준비한다.

전체 GitOps 패치는 **명시적으로 지정한 disposable main checkout**에만 생성한다.
현재 검토한 `feat/helm-chart` 구조가 main에 없으면 먼저 그 구조를 검토·승격해야 한다.
형식이 다른 main에 성공한 것처럼 빈 설정을 작성하지 않는다.

```sh
python scripts/handoff.py --outputs build/deploy/outputs.json \
  --context build/deploy/context.json --settings deployment/handoff-prod.json \
  --out build/handoff --gitops-dir PATH_TO_DISPOSABLE_GITOPS_MAIN
```

`clusters/{env}/bootstrap`, `clusters/{env}/argocd`, `clusters/{env}/platform`과
`envs/{env}/values.yaml`을 채운다. 두 root Application 모두 `clusters/{env}/argocd`를 읽고,
환경별 Karpenter/ESO path와 multi-source values 경로를 사용한다. 환경과 무관한
`platform/gateway-api-crds`는 공유한다. in-cluster 이름은 각 실제 클러스터 안에서 유지한다.
CodeConnections URL, EKS ARN, ECR account/region, LBC VPC/cluster, Karpenter IAM/profile/queue,
subnet·SG selector, ESO region과 앱 secret prefix를 채운다. SG discovery 태그의 존재는
추측하지 않는다. sync 전에 실제 cluster SG의 `karpenter.sh/discovery` 태그를 확인한다.

기존 `apps.*.image.tag`, `seed.data.image.tag`, chart version/targetRevision은 유지한다.
`REPLACE-sha7`은 앱 파이프라인의 게시·승격 작업으로 남는다. charts의 `gateway.yaml`과
`storage.yaml`은 각각 `gateway.loadBalancerAttributes`, `storage.ebsBackupTag`를 실제로
소비하도록 작은 패치를 만든다. **values 추가만으로 게시된 OCI chart 동작이 바뀌지는 않는다.**
0.1.0이 아직 게시 전이면 패치된 0.1.0을 첫 게시한다. 이미 게시됐다면 새 version/tag로
게시한 다음 대상 환경 Application targetRevision을 명시적으로 바꾼다. renderer는 존재하지
않는 버전으로 자동 bump하지 않는다. 기존 EBS 볼륨에는 새 StorageClass 태그가 소급되지 않는다.
기존 StorageClass의 parameters는 immutable이므로 태그 입력을 변경하려면 별도 검토한
migration/recreation 계획이 필요하다. 현재 prod 기본 `Backup=true`는 유지하며 새 dev
클러스터의 gp3에는 `Backup=dev`를 사용한다. 기존 EBS 볼륨 태그는 따로 검토한다.

## 사람의 GitOps PR과 재시도

workflow의 GitHub App token 발급과 자동 PR 생성 step을 제거했다. GitOps App 변수를
등록해도 workflow가 자동으로 저장소를 수정하지 않는다. `handoff.py`의 disposable
checkout 렌더와 `handoff_gitops.py`의 역할 조회/PR ordering helper 및 테스트는 유지한다.
사람이 allowlist artifact와 요구사항을 확인하고 필요하면 disposable checkout에
패치를 생성해 별도 PR을 작성한다. 태그와 chart version은 명시적으로 검토한다.

apply 성공 후 handoff 전달이나 사람의 PR 준비가 실패했다고 같은 plan을 다시 apply하지 않는다.
Terraform은 이미 적용된 plan을 stale로 거부한다. 다음 명령은 같은 main/account/backend
guard를 거쳐 존재하는 state의 deployment_contract로 실제 단계를 추론하고 해당 단계의
readiness를 확인한 다음 init/output만 실행한다. plan/apply 명령은 실행하지 않는다.

```sh
gh workflow run infra.yml --ref main -f operation=export -f environment=prod
# CI 내부 명령
python scripts/deploy.py export --environment prod
```

export에는 stage/ALB/plan run/attempt를 지정할 수 없다. context의 `plan_run_id=null`이며
`source_sha`는 **현재 generator commit**이다. 이 SHA가 state를 apply했다는 증거가 아니다.
export에도 state가 없거나 contract·계정·클러스터·단계가 맞지 않으면 실패한다.
plan/apply/export와 handoff는 동일 환경 concurrency를 공유하고 진행 중 실행을 취소하지 않는다.

## 수동 bootstrap과 NAT 없는 연결

운영자가 다음을 실행한다. cluster 생성은 eksctl privateCluster bootstrap 동작을 사용할 수
있는 외부 실행기에서 수행하며, 생성 후 private API의 kubectl 작업은 VPC에 연결된 Bastion에서 한다.

```sh
eksctl create cluster -f build/handoff/cluster-prod.yaml
# cluster Terraform apply와 Identity Center/CodeConnections 준비 후
eksctl create capability -f build/handoff/argocd-capability.yaml
# capability ACTIVE 확인 및 delivery Terraform apply 이후, GitOps checkout에서
kubectl apply -f clusters/prod/bootstrap/cluster-in-cluster.yaml
kubectl apply -f clusters/prod/bootstrap/appproject-default.yaml
kubectl apply -f clusters/prod/bootstrap/root-app.yaml
```

Bastion 도구(kubectl/Helm/eksctl/AWS CLI)는 00-bootstrap의 Image Builder 파이프라인이 AMI에 구워 둔다.
`python scripts/bake_bastion_ami.py`(이미 구운 이미지는 `--latest`)가 출력한 ID를
`deployment/<env>.json`의 `bastion_ami_id`에 고정한다. [Bastion AMI 절차](../00-bootstrap/README.md#bastion-ami)를 따른다.
VPC 안에서 GitHub·공개 registry에 접속할 수 있다고 가정하지 않는다. 이미지·차트는 ECR에
먼저 미러하고, managed Argo CD는 CodeConnections로 Git 소스를 읽는다. IRSA는 regional STS
endpoint를 사용해야 하며 해당 VPC endpoint와 workload 설정을 검증한다. 앱 이미지 CI와
GitOps chart 게시/이미지 승격, Secrets 값, 실제 백업·복원/애플리케이션 연결 검증은 각 소유자의 작업이다.

## state·plan·실패 진단의 보관 경계

backend는 encrypt=true, use_lockfile=true와 `init -reconfigure -lockfile=readonly`를 사용한다.
plan/apply locking과 5분 lock 대기를 유지한다. binary plan, 전체 review, manifest는 기존
private bucket의 `pipeline/{env}/{run_id}/{attempt}/`에만 저장하고 manifest를 마지막에 올린다.
manifest는 repository/workflow/SHA/environment/backend/account/stage/identity/attempt,
파일 SHA-256과 24시간 만료를 묶는다. apply는 binary의 실제 variables도 확인한다.
해시는 인증 서명이 아니므로 bucket 쓰기 권한이 신뢰 경계다. 만료 검사와 S3 보존 정책은 별개다.

Terraform stdout/stderr와 raw outputs를 GitHub 로그/artifact에 올리지 않는다. 실패 시 원래
exit code를 유지하고 `build/deploy/failure-logs/`에 제한된 권한으로 진단 JSON을 보관한 뒤,
현재 실행의 `pipeline/{env}/{current_run_id}/{attempt}/failure-logs/`로 한 번 private 업로드한다.
공개 로그에는 S3 URI만 남긴다. 업로드도 실패하면 local private 경로만 알리며 그 파일은
runner가 살아 있는 동안만 사용할 수 있다. 진단 업로드 실패는 원래 오류를 가리거나 재귀하지 않는다.
raw `build/`, state, private plan 또는 failure logs 전체를 artifact로 올리지 않는다.

## 구축 뒤 확인

```sh
python scripts/wait_sync.py --environment prod
python scripts/smoke.py --environment prod
```

`smoke.py` 는 기다리지 않고 한 시점을 읽는다. bootstrap 직후나 GitOps PR 병합 직후처럼
변경이 막 반영된 때에는 `wait_sync.py` 가 모든 Application 의 Synced·Healthy 를 확인한 뒤
돌린다. Argo CD 는 Deployment rollout 이 끝나야 Healthy 로 본다. 먼저 기다리지 않으면
`/api/csrf with Origin` 요청이 아직 옛 설정으로 떠 있는 pod 에 닿아 403 으로 실패한다
(2026-09-14 prod 구축에서 값 PR 병합 직후). CI 의 `operation=smoke` 도 기다리지 않는다.

이 검사가 두드리는 호스트는 `deployment/<env>.json` 의 `dns_record_name` 이다. 허용 오리진
목록은 커스텀 도메인 하나만 담으므로 CloudFront 도메인으로 물으면 403 이 된다. edge 가 막
만든 레코드라 세 번까지 20초 간격으로 재시도한다.

병합 직후에는 `wait_sync.py` 도 너무 일찍 끝날 수 있다. Argo CD 가 새 커밋을 아직 읽지
않았으면 Application 은 옛 커밋 기준으로 Synced·Healthy 다. Argo CD 에서 대상 Application 의
sync 커밋이 병합 커밋인지 먼저 보고, 아니면 `HARD REFRESH` 한 뒤 기다린다.

`alb targets` 는 `draining`·`initial` target 을 실패로 보지 않는다. checksum annotation 에 따른
rolling restart 나 Karpenter 노드 통합으로 pod 가 옮겨지면 옛 IP 가 deregistration delay(300초)
동안 `draining` 으로 남는다. target group 마다 `healthy` target 이 하나 이상 있고 그 밖의 상태
(`unhealthy`·`unused` 등)가 없으면 통과하며, ok 줄에 `draining`·`initial` 개수를 함께 적는다.
`healthy` 가 하나도 없는 target group 은 여전히 실패다.

## 오프라인 검증

```sh
python -m pip install -r requirements-ci.txt
python -m unittest discover -s tests -p 'test_*.py' -v
python scripts/validate.py
actionlint
```

Python은 AWS/Terraform/gh 프로세스 경계만 대체하여 실제 orchestration·파일 생성·거부 경로를
검증한다. Helm 3.19.0이 있으면 검토한 GitOps fixture의 실제 chart를 렌더해 ALB/EBS 소비도 확인한다.
CI에는 이 Helm 버전을 설치한다. Terraform은 backend 없는 init/validate와 provider-mocked
plan으로 검증하므로 feature/PR 검사에 AWS credentials가 필요하지 않다.
