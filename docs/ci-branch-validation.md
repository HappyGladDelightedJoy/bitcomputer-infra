# main PR과 수동 인프라 실행

세 저장소의 활성 workflow는 Infra `infra.yml`, EMR `ci.yml`, GitOps `chart.yml`과
`deploy.yml`, 총 네 개다. 모든 main 대상 PR에서 검사하고 사람이 검토·병합한 뒤 main
push에서도 검사한다. Infra/GitOps `feat/dev-layers`, EMR `feat/cicd-pipeline` push도
검사한다. top-level 경로 필터가 없어 문서 PR의 필수 검사도 실행된다.

PR·push와 기본 수동 실행은 AWS 작업을 하지 않는다. 실제 AWS 작업에는 **main의
workflow_dispatch + repository variable `AWS_OPERATIONS_ENABLED=true` + 명시적 작업
선택**이 모두 필요하다. 이 변수는 이번 변경에서 설정하지 않았다. feature 브랜치에서
수동 작업을 선택해도 AWS 자격증명을 취득하지 않는다. workflow는 PR을 작성·승인·병합하지 않는다.

dev/prod는 별도 Terraform state와 클러스터로 구분한다. 브랜치 이름으로 환경을 추론하지
않는다. 각 독립 클러스터에서 namespace/Application `bitcomputer`와 공유 `emr/*`
이미지·차트 경로를 사용한다. 실제 Blue/Green 리소스 구현, AWS 배포와 라이브 검증은
이번 작업에서 수행하지 않았다.

`Terraform schema and mock plans`는 Ubuntu 24.04, timeout 20분에서 기존 세 Terraform
root의 schema/format, dev/prod mock plan과 모든 Python deployment/handoff 테스트를
실행한다. pinned PyYAML과 Helm을 설치해 실제 handoff chart 렌더도 검사한다.

PR #13의 `terraform-deploy.yml` saved-plan 엔진을 `infra.yml`로 통합했다. `operation`의
기본값은 `validate`이며 `plan`, `apply`, `export`에 `environment: dev|prod`를 명시한다.
saved plan의 run/attempt/SHA/workflow/environment/backend/expiry/hash 검증, 비공개
실패 진단, allowlist handoff artifact는 유지한다. 이전 ad-hoc dev plan/apply는 제거했다.
기존 `terraform-deploy.yml`에서 만든 plan은 새 workflow 경로와 바인딩이 달라 재사용하지
않는다. main 승격 후 `infra.yml`에서 새 plan을 생성하고 검토한다.

`apply`와 `create-cluster`/`create-capability`에는 `confirm_commit`에 전체 40자리 현재
main SHA도 필요하다. create 작업은 **environment=dev 전용**이며 기존
`eksctl/cluster-dev.yaml`, `eksctl/argocd-capability-dev.yaml`의 실제 대상 설정을 사용한다.
두 config의 REPLACE 값, region/cluster, IAM·Identity Center·CodeConnections와 역할 권한을
운영자가 준비해야 한다. prod eksctl은 handoff에서 생성한 config를 사람이 실행한다.

역할은 기존 main-only `AWS_ROLE_ARN`이며 GitHub Environment로 OIDC subject를 바꾸지
않는다. state/계정/리전과 운영 선행조건은 [배포 runbook](terraform-deployment.md)을 따른다.
자동 App token 및 GitOps PR step은 제거했으며 재사용 가능한 handoff/PR helper CLI와
오프라인 테스트는 보존했다. 사람은 allowlist artifact를 검토해 GitOps PR을 작성한다.

```sh
python -m pip install -r requirements-ci.txt
python -m unittest discover -s tests -p 'test_*.py' -v
python scripts/validate.py
actionlint .github/workflows/infra.yml
```
