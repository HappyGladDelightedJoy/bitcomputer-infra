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

## ECR: 콘솔에서 먼저 만든 저장소를 import 한다

`50-ecr.tf`의 `ecr_repositories`에는 이미 계정에 존재하는 저장소도 들어있다.
그대로 `apply`하면 "저장소가 이미 있다"는 오류가 난다. **`apply` 전에 아래
import를 먼저 실행한다.**

```bash
terraform import 'aws_ecr_repository.this["emr/seeder"]' emr/seeder
terraform import 'aws_ecr_repository.this["emr/mirror/arangodb"]' emr/mirror/arangodb
terraform import 'aws_ecr_repository.this["emr/mirror/aws-load-balancer-controller"]' emr/mirror/aws-load-balancer-controller
```

`emr/seeder`가 필요한 이유는 이름이 바뀐 게 아니라 **애초에 코드가 실제 계정과
어긋나 있었기 때문**이다 — 코드에는 `emr/seed-data`로 적혀 있었지만 계정에는
`emr/seed-data`가 없고 `emr/seeder`만 있다. import 하지 않고 `apply`하면
`emr/seed-data`라는 새 저장소가 하나 더 생기고 실제로 쓰는 `emr/seeder`는
Terraform이 모르는 상태로 남는다.

`emr/mirror/arangodb`·`emr/mirror/aws-load-balancer-controller`는 이번 브랜치
이전에 콘솔에서 수동으로 만들어 이미 쓰고 있던 저장소라 import 대상이다. 그 외
`emr/mirror/*` 저장소(karpenter·metrics-server·external-secrets·argocd·redis·
aws-cli)는 이번에 신설하는 것이라 import가 필요 없다.

## GitHub Actions 역할이 둘인 이유

```
github-actions-terraform   bitcomputer-infra.  Terraform apply.  PowerUserAccess 기반
github-actions-gitops      bitcomputer-gitops. ECR push 전용.  emr/charts/bitcomputer만
```

gitops 저장소는 Terraform을 실행하지 않고 Helm Chart를 ECR OCI Registry에
package+push만 한다. 같은 Role을 재사용하면 Chart 배포 워크플로가 실수로 또는
탈취당했을 때 계정 전체 자원을 건드릴 수 있는 권한을 갖게 된다 — 권한을
저장소 단위로 쪼갠 이유다.

신뢰 정책의 `sub` 조건은 GitHub Actions OIDC 토큰의 Immutable ID 형식과 기존
`owner/repo` 형식을 모두 허용한다(`StringLike`). 어느 형식이 실제로 발급되는지는
조직의 OIDC 설정에 달려 있어 배포 시점에 고정할 수 없기 때문이다.
