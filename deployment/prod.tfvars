# prod 로컬 apply 입력. 2026-09-07 구축 완료 시점의 실측값이다.
#
#   cp deployment/prod.tfvars environments/prod/terraform.tfvars
#
# CI(scripts/deploy.py)는 이 파일이 아니라 deployment/prod.json 을 읽고, 네 단계
# 플래그와 alb_arn 은 stage 에서 만든다. 아래 값 중 그 여섯을 뺀 나머지는
# prod.json 과 같아야 한다 - 둘 중 하나만 고치면 CI 와 로컬 plan 이 갈린다.
# 비밀은 없다(계정 ID·ARN·로그 그룹 이름·번들 해시뿐).
#
# prod: 독립 VPC/state. NAT/인터넷 경로 없이 VPC Endpoint를 사용한다.
environment               = "prod"
region                    = "ap-northeast-2"
eks_cluster_name          = "emr-platform-prod"
vpc_cidr                  = "10.0.0.0/16"
private_app_subnet_cidrs  = ["10.0.10.0/24", "10.0.11.0/24", "10.0.12.0/24"]
private_data_subnet_cidrs = ["10.0.20.0/24", "10.0.21.0/24", "10.0.22.0/24"]

# 클러스터 생성 전에는 아래 값 모두 false. Argo CD는 capability ACTIVE 후, CloudFront는 ALB 생성 후 켠다.
enable_karpenter              = true
enable_bastion_cluster_access = true
enable_argocd_cluster_access  = true
enable_cloudfront             = true
enable_app_s3_access          = false
alb_arn                       = "arn:aws:elasticloadbalancing:ap-northeast-2:987622176301:loadbalancer/app/k8s-bitcompu-bitcompu-8ad6e4111b/d86c46ebea624634"
domain_name                   = ""

# 수집 경로: RDS→CloudWatch, WAF→us-east-1 CloudWatch, CloudFront v2→S3.
# ALB는 output의 속성을 GitOps LBC에 추가해야 수집이 시작된다.
enable_access_logs              = true
enable_waf_logging              = true
enable_data_alarms              = false
data_alarm_actions              = []
enable_cloudwatch_observability = false

# 새 RDS에는 빈 집합. 이미 자동 생성된 그룹이 있는 경우 해당 유형을 넣어 import한다.
existing_rds_log_types = []
# foundation apply 후 output mq_general_log_group의 값을 넣으면 import + retention 관리.
mq_log_group_name = "/aws/amazonmq/broker/b-6e461f55-9ea1-4932-8d8d-9805e340566e/general"

# 도구 번들을 bastion/ 아래 업로드한 후 { key = "bastion/tools-v1.tar.gz", sha256 = "64자리 실제 해시" } 입력.
bastion_tools_bundle = { key = "bastion/tools-v1.tar.gz", sha256 = "db03abb993bd907f742141b48ca06c2ddc594e2f6c72e7dc8a39b3ca13a68af3" }
# 현재 차트는 X-ray 파일을 EFS/이미지에서 사용한다. S3 소비자가 생길 때만 SA 계약을 추가한다.
workload_s3_access = {}

# 기존 prod 보관 일수는 유지한다. data 브랜치의 장기 보관 정책은 문서의 profile 참고.
rds_backup_retention_days       = 7
backup_retention_days           = 7
logs_expiration_days            = 90
logs_ia_transition_days         = 30
logs_glacier_transition_days    = null
xray_noncurrent_expiration_days = 30

backup_selection_tag_key   = "Backup"
backup_selection_tag_value = "true"

# Main's explicit MySQL patch/family profile. Availability and upgrade effects
# must be reviewed in the target region before any live plan/apply.
# Omit these to preserve the established engine default (8.4).
rds_engine_version         = "8.4.11"
rds_parameter_group_family = "mysql8.4"

# CloudFront에서 ALB로 들어오는 인바운드 규칙을 Terraform이 관리할지 여부.
manage_alb_ingress    = false
alb_security_group_id = ""

# 커스텀 도메인을 사용하는 경우 설정한다. 지정하면 20-security가 새 인증서를
# 요청하지 않고 이 ARN을 그대로 CloudFront에 전달한다.
acm_certificate_arn = null

# Existing deployments keep emr_admin and the AWS-managed password-secret key.
# New deployments may explicitly set rds_master_username and
# rds_master_user_secret_kms_key_id after reviewing application and KMS access.
