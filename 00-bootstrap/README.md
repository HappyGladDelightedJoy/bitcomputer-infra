# 00-bootstrap

state 를 담을 것을 만든다. **이 레이어만 로컬 state 를 쓴다** — 자기 자신을 담을
버킷을 만드는 중이라 원격에 둘 곳이 없다.

## 만드는 것

```
S3 버킷        emr-platform-tfstate-<account-id>
               버전 관리, SSE-S3(AES256), Public Access Block 전체, prevent_destroy
IAM OIDC       GitHub Actions 용. 장수명 액세스 키를 만들지 않는다
               - bitcomputer-infra: Terraform 실행 Role (PowerUserAccess + 범위 좁힌 IAM)
               - bitcomputer-gitops: ECR push 전용 Role (emr/charts/bitcomputer만)
ECR            애플리케이션 이미지 · Helm Chart · 서드파티 미러 저장소
Image Builder  Bastion AMI 파이프라인. 굽기 전용 VPC(퍼블릭 서브넷 + IGW, 인바운드 없음)
```

## 주의

**로컬 state 를 Git 에 커밋하지 않는다.** 분실하면 버킷 관리가 어려워지므로
암호화된 안전한 위치에 따로 백업하고, 이 작업 담당자를 제한한다.

DynamoDB 락 테이블은 만들지 않는다. `use_lockfile = true` 로 S3 가 직접 잠근다.

## 이 층이 계정의 유일한 소유자다 — import 가 필요 없다

PoC 동안 CLI 로 만들었던 ECR 저장소 11개, GitHub OIDC 공급자, 앱 CI 역할
(`bitcomputer-ci-ecr`)은 **2026-09-03 에 전부 지웠다.** 이 층을 처음 apply 하면
그 자리를 Terraform 이 처음부터 만든다. 콘솔이나 CLI 로 먼저 만들어 두지
않는다 — 만들면 "이미 있다" 오류가 나고, import 로 봉합해야 한다.

혹시 남아 있는 것이 있으면 apply 전에 확인한다:

```bash
aws ecr describe-repositories --query 'repositories[].repositoryName' --output text
aws iam list-open-id-connect-providers
```

있으면 그것만 import 한다. 예: `terraform import 'aws_ecr_repository.this["emr/seeder"]' emr/seeder`,
`terraform import aws_iam_openid_connect_provider.github_actions arn:aws:iam::<계정>:oidc-provider/token.actions.githubusercontent.com`.

저장소 이름은 앱 레포 CI(`ci.yml`)와 gitops 차트의 `image.repository` 가 그대로
참조한다. `emr/seeder` 는 시더 이미지다(예전 코드의 `emr/seed-data` 는 CI 가
미는 이름과 어긋나 있던 오기).

**apply 뒤 할 일.** 출력 `github_actions_app_role_arn` 을 앱 레포의 GitHub
variable `AWS_CI_ROLE_ARN` 에, `github_actions_gitops_role_arn` 을 gitops 레포의
`AWS_GITOPS_ROLE_ARN` 에 넣는다. 그 전까지 두 레포의 push 잡은 실패한다(빌드·
스캔은 돈다).

## GitHub Actions 역할이 셋인 이유

```
github-actions-terraform   bitcomputer-infra.   Terraform apply.  PowerUserAccess 기반
github-actions-gitops      bitcomputer-gitops.  ECR push 전용.  emr/charts/bitcomputer 만
github-actions-app         bitcomputer-emr.     ECR push 전용.  emr/<이미지> 8개만. 차트·미러 제외
```

레포마다 역할이 하나다. gitops 는 Helm Chart 를, 앱 레포는 컨테이너 이미지를
ECR 에 package+push 만 한다. 같은 Role 을 재사용하면 한 레포의 워크플로가
실수로 또는 탈취당했을 때 다른 레포의 산출물이나 계정 전체 자원을 건드릴 수
있는 권한을 갖게 된다 — 권한을 저장소 단위로 쪼갠 이유다. 앱 역할이 미러
저장소를 못 미는 것도 같은 선이다: 미러는 사람이 `scripts/mirror-images.sh`
로 민다.

신뢰 정책의 `sub` 조건은 GitHub Actions OIDC 토큰의 Immutable ID 형식과 기존
`owner/repo` 형식을 모두 허용한다(`StringLike`). 어느 형식이 실제로 발급되는지는
조직의 OIDC 설정에 달려 있어 배포 시점에 고정할 수 없기 때문이다.

## 관측 준비

prod 의 `enable_datadog_privatelink` · `enable_observability_pipeline` 을 켜기 전에 이 층을
먼저 apply 한다. 켜는 데 필요한 것 두 가지가 여기 있다.

```
ECR 미러   emr/mirror/otel-collector-contrib    Collector 이미지(contrib 배포판)
           emr/mirror/opentelemetry-collector   Helm 차트. 이름은 helm push 가 차트 이름으로 정한다
PassRole   streams.metrics.cloudwatch · firehose   메트릭 스트림 -> Firehose -> Datadog
           vpc-flow-logs · cloudtrail              Flow Logs(REJECT) · CloudTrail -> CloudWatch Logs
```

미러 역할(`37-github-oidc-mirror.tf`)의 push 권한은 `emr/mirror/` 로 시작하는 저장소
목록에서 파생되므로 따로 고치지 않는다. 앱 역할은 미러를 빼고 파생되므로 늘지 않는다.

그 밖의 자원 - CloudWatch 지표 필터·쿼리 정의·경보·메트릭 스트림, Firehose, Secrets
Manager, SNS, CloudTrail, Flow Logs, ElastiCache 로그 전달, 교차 리전 엔드포인트의
`vpce:AllowMultiRegion`, us-east-1 자원 - 은 PowerUserAccess 에 이미 있다. 새 역할과
정책은 이름이 `emr-platform-prod-` 로 시작해야 하고(`path` 는 기본값 `/`), AWS 관리형
정책은 `40-github-actions-permissions.tf` 의 승인 목록에 있는 것만 붙일 수 있다.

순서는 이 층 apply → gitops mirror 워크플로 → prod flag 다. flag 를 먼저 켜면 CI apply
가 PassRole 에서 AccessDenied 로 멈춘다. 이 층의 plan 은 추가 2(저장소)·변경 2
(`emr-platform-github-actions-mirror-ecr` · `emr-platform-github-actions-project-iam` 정책)·
삭제 0 이어야 한다.

## Bastion AMI

prod Bastion 은 도구(kubectl · helm · eksctl · AWS CLI)가 구워진 AMI 로 뜬다.
AMI 는 prod 철거에서 살아남아야 해서 이 층의 Image Builder 파이프라인이 굽는다.

```
deployment/bastion-tools.json   버전 · URL · 업스트림 sha256 (유일한 입력)
        |
        v
70-bastion-image.tf             컴포넌트: 받기 -> sha256sum -c -> 설치 -> 검사
        |                       레시피: AL2023(x.x.x) + 20GB gp3, alias/aws/ebs 로 암호화
        v
scripts/bake_bastion_ami.py     파이프라인 실행 -> 대기 -> AMI 검사 -> ID 출력
        |
        v
deployment/prod.json            "bastion_ami_id": "ami-..."  (사람이 고정한다)
```

**굽기.** apply 뒤 한 번, 그리고 도구 버전을 올릴 때마다.

```bash
python scripts/bake_bastion_ami.py            # 30분 안팎
python scripts/bake_bastion_ami.py --latest   # 이미 구운 최신 이미지의 ID 만
```

스크립트는 ID 를 출력하기 전에 AMI 가 이 계정 소유이고 스냅샷이 전부
`alias/aws/ebs` 로 암호화됐는지 확인한다. **고객 관리형 키는 거부한다** - prod
KMS 키는 철거할 때마다 삭제 대기로 넘어가서, 그 키로 암호화한 AMI 는 다음 구축에서
부팅하지 못한다.

**패치.** 파이프라인은 매달 1일에 부모 AL2023 이 갱신됐는지 보고, 갱신됐을 때만
다시 굽는다. 새 AMI 가 생겨도 prod 는 `prod.json` 에 고정한 ID 를 쓴다 - 교체는
사람이 ID 를 바꿀 때만 일어난다. 운영 중인 Bastion 을 새 AMI 로 바꾸는 apply 는
교체(삭제)라서 CI 가 막는다. 새로 구축할 때는 생성이라 막히지 않는다.

**정리.** 수명 주기 정책은 두지 않았다. prod 가 고정한 ID 를 모르고 지울 수 있기
때문이다. 오래된 AMI 는 사람이 지우고, **스냅샷도 같이 지운다** -
`deregister-image` 만으로는 스냅샷이 남는다.

**굽기 전용 VPC.** 도구 업스트림과 AL2023 저장소에 닿으려면 인터넷이 필요하다.
`10.250.0.0/24` 에 퍼블릭 서브넷 하나와 IGW 만 둔다. 보안 그룹은 443 아웃바운드만
열고 인바운드 규칙이 없다. prod·dev VPC 와 피어링하지 않는다. 인스턴스는 굽는
동안만 뜨고, 실패하면 바로 종료된다(`terminate_instance_on_failure`).
