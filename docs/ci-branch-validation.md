# feat/dev-layers workflow 검증

이 브랜치에는 `infra.yml`과 `terraform-deploy.yml`의 두 실행 경로가 있습니다.
기존 `terraform-validate.yml`은 삭제를 유지하고, 오프라인 검증을 `infra.yml`의
`Terraform schema and mock plans` job으로 통합했습니다. 이 job은 기존
`scripts/validate.py` 검사와 PyYAML 6.0.3, Helm 3.19.0을 사용하는 배포·handoff
Python 테스트를 함께 실행합니다.

`feat/dev-layers` push, `main` 또는 `feat/dev-layers`를 대상으로 하는 PR, 기본 수동
`validate` 실행은 위 오프라인 검사만 수행합니다. dev/prod/bootstrap 세 루트를
검사하지만 실제 AWS 계정, remote backend, 인프라에 접근하지 않습니다.

`Terraform deployment` (`terraform-deploy.yml`)는 main에서 dev/prod의 단계별
저장 plan 검토·적용과 출력 renderer를 실행하는 별도 경로입니다. 저장 plan의
run/attempt·SHA·만료·hash 검증, 단계 readiness, 비공개 진단과 handoff 보장은 이
경로에 속합니다. 활성화에는 별도 main 승격과 운영자 설정이 필요하며 기존
main-only bootstrap OIDC trust를 변경하지 않습니다. 상세 절차는
[Terraform 배포 운영 절차](terraform-deployment.md)를 따릅니다.

`Infra dev CI and operations` (`infra.yml`)의 실험용 dev 수동 plan/apply 및
create-cluster/create-capability job은 기존 구현을 그대로 보존했습니다. 이 별도
경로가 통합만으로 저장 plan 배포 경로의 보장이나 output renderer를 얻는 것은
아닙니다. 특히 정보 제공용 plan run과 달리 dev apply는 승인된 실행 안에서 새 plan을
생성합니다. 수동 운영 job은 push/PR 또는 이번 통합으로 자동 실행되지 않습니다.

실제 AWS plan/apply/클러스터 생성은 이번 검증에서 실행하지 않습니다. 향후 수동
작업을 사용하려면 `AWS_DEV_INFRA_ROLE_ARN`, `DEV_TF_STATE_BUCKET`,
`DEV_TF_STATE_KEY`와 `TF_DEV_TFVARS_JSON`을 별도로 구성해야 합니다.
운영용 기존 변수로 대체하지 않으며 state key는 `dev/`로 시작해야 합니다.
입력의 environment는 dev, cluster는 emr-platform-dev만 허용합니다.

`eksctl/cluster-dev.yaml`과 `argocd-capability-dev.yaml`은 별도 dev 템플릿입니다.
기존 prod 설정은 수정하지 않았습니다. 향후 실행 전에 dev VPC/subnet 및 실제
Identity Center 값을 확인해야 하며, 초기 클러스터 생성 중 public endpoint 사용은
원본 privateCluster 생성 절차를 따릅니다.

`cluster-dev.yaml`의 `REPLACE_DEV_RDS_MASTER_SECRET_ARN`은 향후 실행 담당자가 dev
RDS의 `manage_master_user_password`가 생성한 마스터 시크릿의 정확한 ARN으로
교체해야 합니다. 계정 전체의 RDS 관리형 시크릿을 허용하는 wildcard는 사용하지
않습니다. `create-cluster` 검증은 YAML을 파싱한 뒤 남은 모든 `REPLACE` 표시를
거부하므로, 이 ARN과 VPC/subnet 자리표시자를 채우기 전에는 실제 클러스터 생성
단계로 진행하지 않습니다.

수동 변경 job의 GitHub Environment는 `development-infra`입니다. 해당 Environment
subject와 `feat/dev-layers`용 OIDC trust, dev 자원으로 제한한 AWS 정책이 필요합니다.
워크플로가 이 설정을 생성하거나 운영 권한을 확장하지 않습니다.

이 통합은 dev용 역할·Environment 자격증명이나 trust를 provision하지 않습니다.
main 저장 plan 경로에서는 bootstrap/eksctl/kubectl 작업이 계속 운영자 수동 작업으로
남습니다. 이 브랜치의 main 승격이나 수동 AWS 운영 job 실행은 별도 절차입니다.
