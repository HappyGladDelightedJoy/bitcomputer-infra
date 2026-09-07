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
