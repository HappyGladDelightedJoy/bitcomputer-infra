# feat/dev-layers workflow 검증

이 브랜치의 workflow는 `infra.yml` 하나입니다. 기존 `terraform-validate.yml`의
`scripts/validate.py` 검사를 포함하며 중복 실행 파일은 이 브랜치에서만 교체했습니다.

브랜치 push, 이 브랜치로의 PR, 기본 수동 `validate` 실행은 Terraform fmt/validate와
mock provider 테스트만 수행합니다. dev/prod/bootstrap 세 루트를 검사하지만 실제
AWS 계정, remote backend, 인프라에 접근하지 않습니다.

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

PR 작성·승인·병합은 사람이 수행합니다. 이 브랜치를 main으로 병합하거나 다른
브랜치에 workflow 파일을 적용하지 않았습니다.
