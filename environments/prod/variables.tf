variable "project_name" {
  description = "모든 자원 이름과 태그의 접두사."
  type        = string
  default     = "emr-platform"
}

variable "enable_sanitized_edge_logs" {
  description = "Opt-in only after reviewing the allowlist: send sanitized CloudFront/WAF summaries to Datadog AP1. Raw logs stay in AWS."
  type        = bool
  default     = false
  nullable    = false
  validation {
    condition     = !var.enable_sanitized_edge_logs || (var.enable_observability_pipeline && var.enable_cloudfront)
    error_message = "Sanitized edge logs require the observability pipeline and edge stage."
  }
}

variable "environment" {
  description = "prod | dev. VPC 부터 분리된다."
  type        = string
  default     = "prod"

  validation {
    condition     = contains(["prod", "dev"], var.environment)
    error_message = "environment 는 prod 또는 dev 여야 한다."
  }
}

variable "region" {
  description = <<-EOT
    기본 리전. CloudFront·WAF·ACM 은 이 값과 무관하게 us-east-1 을 쓴다
    (10-providers.tf 의 us_east_1 alias).
  EOT
  type        = string
  default     = "ap-northeast-2"
}

variable "vpc_cidr" {
  description = "prod 10.0.0.0/16 · dev 10.1.0.0/16. GCP DR 대역과 겹치지 않게 둔다."
  type        = string
}

variable "private_app_subnet_cidrs" {
  description = <<-EOT
    EKS 노드와 ALB 가 들어간다. AZ 순서(a·b·c)와 같은 순서로 준다.

    **/24 를 유지한다.** VPC CNI 는 파드마다 VPC IP 를 할당하므로 IP 를 먹는 것은
    노드 수가 아니라 파드 수다. /24 는 AWS 예약 5개를 빼고 251개이고, t3.medium
    노드 하나가 ENI 3개 x 6 IP 로 약 17개를 잡는다.
  EOT
  type        = list(string)

  validation {
    condition     = length(var.private_app_subnet_cidrs) == 3
    error_message = "AZ 3개에 하나씩, 정확히 3개여야 한다."
  }
}

variable "private_data_subnet_cidrs" {
  description = <<-EOT
    RDS · ElastiCache · AmazonMQ · EFS 마운트 타깃이 들어간다.

    앱과 서브넷을 나눈 이유가 IP 다. 같은 서브넷에 두면 데이터 자원이 잡는
    IP 만큼 파드 몫이 준다.
  EOT
  type        = list(string)

  validation {
    condition     = length(var.private_data_subnet_cidrs) == 3
    error_message = "AZ 3개에 하나씩, 정확히 3개여야 한다."
  }
}

variable "eks_cluster_name" {
  description = <<-EOT
    eksctl 이 만들 EKS 클러스터 이름.

    10-network 의 서브넷 태그(kubernetes.io/cluster/<이름>, karpenter.sh/discovery),
    45-karpenter 의 OIDC 조회·인터럽션 큐 이름, eksctl/cluster-prod.yaml 의
    metadata.name 이 전부 이 값과 같아야 한다.
  EOT
  type        = string
  default     = "emr-platform-prod"
}

variable "enable_cloudwatch_observability" {
  description = <<-EOT
    CloudWatch Container Insights 준비. true 면 15-vpc-endpoints 가 `monitoring`
    엔드포인트를, 45-karpenter 가 노드 역할에 CloudWatchAgentServerPolicy 를 더한다.
    애드온 자체(amazon-cloudwatch-observability)는 eksctl/cluster-prod.yaml 의
    주석을 풀어 켠다. 기본 false. 데이터 경보는 enable_data_alarms로 별도 설정한다.
  EOT
  type        = bool
  default     = false
}

variable "enable_datadog_privatelink" {
  description = <<-EOT
    Datadog AP1 PrivateLink. true 면 15-vpc-endpoints 가 ap-northeast-1 의 Datadog
    엔드포인트 서비스 4개(api·traces·logs·orchestrator)에 교차 리전 Interface Endpoint 와 전용 SG 를
    만든다. 서브넷은 AZ ID apne2-az1·apne2-az3 만 쓴다. 기본 false.
  EOT
  type        = bool
  default     = false
  nullable    = false
}

variable "enable_observability_pipeline" {
  description = <<-EOT
    Datadog 관측 경로(60-observability: Metric Streams·Firehose 서울·us-east-1, EMR/Logs
    지표 필터·로그 쿼리·전달 경보·빈 시크릿·통합 역할)와 각 모듈의 로그 소스(Flow Logs
    REJECT·CloudTrail·Redis slow-log·SSM 세션 로그)를 켠다. EKS 로그 필터는 cluster
    단계(enable_karpenter)부터 붙는다. 시크릿 값은 손으로 넣는다. 기본 false.
  EOT
  type        = bool
  default     = false
  nullable    = false
}


variable "rds_instance_class" {
  description = "RDS 인스턴스 클래스"
  type        = string
  default     = "db.t3.medium"
}

variable "rds_engine_version" {
  description = "RDS MySQL 엔진 버전"
  type        = string
  default     = "8.4"
}

variable "rds_multi_az" {
  description = "RDS Multi-AZ 활성화 여부"
  type        = bool
  default     = true
}

variable "rds_backup_retention_days" {
  description = "RDS 자동 백업 보존 기간(일)"
  type        = number
  default     = 7
}

variable "rds_deletion_protection" {
  description = "RDS 삭제 보호 활성화 여부"
  type        = bool
  default     = true
}

variable "redis_node_type" {
  description = "ElastiCache Redis 노드 타입"
  type        = string
  default     = "cache.t3.medium"
}

variable "redis_engine_version" {
  description = "ElastiCache Redis 엔진 버전"
  type        = string
  default     = "7.1"
}

variable "redis_replicas" {
  description = <<-EOT
    Primary 외 Replica 개수. 0이면 단일 노드로 두고 Multi-AZ/자동 장애 조치를
    끈다 — Replica가 없으면 장애 조치할 대상이 없어서다.
  EOT
  type        = number
  default     = 1
}

variable "redis_parameter_group_family" {
  description = "ElastiCache Redis 파라미터 그룹 family. 7.x 는 마이너 버전과 무관하게 redis7 하나다."
  type        = string
  default     = "redis7"
  nullable    = false

  validation {
    condition = try(
      var.redis_parameter_group_family == "redis${split(".", var.redis_engine_version)[0]}" ||
      var.redis_parameter_group_family == "redis${split(".", var.redis_engine_version)[0]}.x",
      false
    )
    error_message = "The Redis parameter family must match the engine major version."
  }
}

variable "redis_maxmemory_policy" {
  description = <<-EOT
    Redis 축출 정책. 기본값 volatile-ttl 은 TTL 이 짧은 키부터 버려서, 120~600초짜리 읽기
    캐시가 최대 28800초짜리 로그아웃 토큰 블랙리스트보다 먼저 축출되게 한다. 엔진 기본값
    volatile-lru 로 두면 조회가 뜸한 블랙리스트 키가 먼저 밀려나 로그아웃이 풀릴 수 있다.
  EOT
  type        = string
  default     = "volatile-ttl"
  nullable    = false

  validation {
    condition = contains([
      "volatile-lru", "allkeys-lru", "volatile-lfu", "allkeys-lfu",
      "volatile-random", "allkeys-random", "volatile-ttl", "noeviction",
    ], var.redis_maxmemory_policy)
    error_message = "maxmemory-policy must be one of the values ElastiCache allows for the redis7 family."
  }
}

variable "mq_instance_type" {
  description = <<-EOT
    AmazonMQ 브로커 인스턴스 타입. `mq.t3.micro`는 선택지가 아니다 — 신규 생성이
    막혔고 RabbitMQ 4.2는 mq.m7g 계열에서만 지원한다.
  EOT
  type        = string
  default     = "mq.m7g.medium"
}

variable "mq_engine_version" {
  description = "AmazonMQ RabbitMQ 엔진 버전"
  type        = string
  default     = "4.2"
}

variable "mq_deployment_mode" {
  description = "AmazonMQ 배포 모드. CLUSTER_MULTI_AZ는 Subnet 3개, SINGLE_INSTANCE는 1개가 필요하다."
  type        = string
  default     = "CLUSTER_MULTI_AZ"

  validation {
    condition     = contains(["CLUSTER_MULTI_AZ", "SINGLE_INSTANCE"], var.mq_deployment_mode)
    error_message = "mq_deployment_mode는 CLUSTER_MULTI_AZ 또는 SINGLE_INSTANCE여야 한다."
  }
}

variable "mq_username" {
  description = "AmazonMQ RabbitMQ 관리자 사용자명"
  type        = string
  default     = "emradmin"
}

variable "efs_transition_to_ia" {
  description = "EFS Standard-IA로 전환할 미접근 기간"
  type        = string
  default     = "AFTER_30_DAYS"
}

variable "backup_retention_days" {
  description = "AWS Backup 보존 기간(일)"
  type        = number
  default     = 7
}

variable "rds_allocated_storage" {
  description = "RDS 초기 gp3 용량(GiB)."
  type        = number
  default     = 20

  validation {
    condition     = var.rds_allocated_storage >= 20
    error_message = "RDS gp3는 최소 20GiB가 필요하다."
  }
}

variable "rds_max_allocated_storage" {
  description = "RDS 자동 확장 상한(GiB)."
  type        = number
  default     = 100

  validation {
    condition     = var.rds_max_allocated_storage >= ceil(var.rds_allocated_storage * 1.1)
    error_message = "자동 확장 상한은 초기 용량보다 최소 10% 커야 한다."
  }
}

variable "rds_backup_window" {
  description = "RDS 자동 백업 창(UTC)."
  type        = string
  default     = "18:00-19:00"
}

variable "rds_maintenance_window" {
  description = "RDS 정비 창(UTC), 백업 창과 분리."
  type        = string
  default     = "mon:19:30-mon:20:30"
}

variable "rds_log_retention_days" {
  description = "RDS error/slowquery CloudWatch 보관 일수."
  type        = number
  default     = 30
}

variable "rds_slow_query_threshold_seconds" {
  description = "MySQL long_query_time(초)."
  type        = number
  default     = 2

  validation {
    condition     = var.rds_slow_query_threshold_seconds >= 0
    error_message = "슬로우 쿼리 임계값은 0 이상이어야 한다."
  }
}

variable "logs_ia_transition_days" {
  description = "로그 Standard-IA 전환 일수. null이면 전환하지 않는다."
  type        = number
  default     = 30

  validation {
    condition     = var.logs_ia_transition_days == null ? true : var.logs_ia_transition_days >= 30
    error_message = "Standard-IA는 최소 30일 이후 전환한다."
  }
}

variable "logs_glacier_transition_days" {
  description = "로그 Glacier IR 전환 일수. 기본 null; 365일 보관 예시는 90일."
  type        = number
  default     = null

  validation {
    condition     = var.logs_glacier_transition_days == null ? true : var.logs_glacier_transition_days >= coalesce(var.logs_ia_transition_days, 0) + 30
    error_message = "Glacier IR 전환은 IA 최소 저장 기간 30일 이후여야 한다."
  }
}

variable "logs_expiration_days" {
  description = "로그 최신 객체 만료 일수. 기존 prod의 90일 기본값 유지."
  type        = number
  default     = 90

  validation {
    condition     = var.logs_expiration_days >= max(coalesce(var.logs_ia_transition_days, 0) + 30, var.logs_glacier_transition_days == null ? 1 : var.logs_glacier_transition_days + 90)
    error_message = "로그 만료는 IA 30일 및 Glacier IR 90일 최소 저장 기간 이후여야 한다."
  }
}

variable "logs_noncurrent_expiration_days" {
  description = "로그 이전 버전 보관 일수."
  type        = number
  default     = 30
}

variable "xray_ia_transition_days" {
  description = "X-ray Standard-IA 전환 일수. 최신 객체 자동 만료는 하지 않는다."
  type        = number
  default     = 60

  validation {
    condition     = var.xray_ia_transition_days >= 30
    error_message = "X-ray IA 전환은 최소 30일 이후여야 한다."
  }
}

variable "xray_noncurrent_expiration_days" {
  description = "X-ray 이전 버전 보관 일수. 기존 prod 기본값 유지."
  type        = number
  default     = 30
}

variable "redis_snapshot_retention_days" {
  description = "Redis 자동 스냅샷 보관 일수."
  type        = number
  default     = 7

  validation {
    condition     = var.redis_snapshot_retention_days >= 0 && var.redis_snapshot_retention_days <= 35
    error_message = "Redis 스냅샷 보관은 0~35일이다."
  }
}

variable "redis_snapshot_window" {
  description = "Redis 스냅샷 창(UTC)."
  type        = string
  default     = "17:00-18:00"
}

variable "redis_maintenance_window" {
  description = "Redis 정비 창(UTC)."
  type        = string
  default     = "sun:18:30-sun:19:30"
}

variable "mq_log_group_name" {
  description = "브로커가 만든 general 로그 그룹 이름. 배포 스크립트가 state 와 CloudWatch 에서 찾아 넣는다. 비어 있으면 보관 기간 관리를 보류한다."
  type        = string
  default     = ""

  validation {
    condition     = var.mq_log_group_name == "" || can(regex("^/aws/amazonmq/broker/b-[a-z0-9-]+/general$", var.mq_log_group_name))
    error_message = "브로커 output의 실제 /aws/amazonmq/broker/b-.../general 이름을 입력한다."
  }
}

variable "mq_log_retention_days" {
  description = "import한 Amazon MQ general 로그 보관 일수."
  type        = number
  default     = 30
}

variable "backup_schedule" {
  description = "AWS Backup 스케줄(UTC)."
  type        = string
  default     = "cron(0 3 * * ? *)"
}

variable "backup_start_window" {
  description = "백업 시작 유예 시간(분)."
  type        = number
  default     = 60

  validation {
    condition     = var.backup_start_window >= 60
    error_message = "AWS Backup 시작 창은 최소 60분이다."
  }
}

variable "backup_completion_window" {
  description = "백업 시작 후 완료 제한(분)."
  type        = number
  default     = 180

  validation {
    condition     = var.backup_completion_window > 0
    error_message = "백업 완료 창은 양수여야 한다."
  }
}

variable "backup_selection_tag_key" {
  description = "GitOps EBS StorageClass tagSpecification의 키."
  type        = string
  default     = "Backup"

  validation {
    condition     = trimspace(var.backup_selection_tag_key) != ""
    error_message = "백업 태그 키는 비어 있을 수 없다."
  }
}

variable "backup_selection_tag_value" {
  description = "GitOps EBS StorageClass tagSpecification의 값. dev는 dev를 사용한다."
  type        = string
  default     = "true"

  validation {
    condition     = trimspace(var.backup_selection_tag_value) != ""
    error_message = "백업 태그 값은 비어 있을 수 없다."
  }
}

variable "enable_data_alarms" {
  description = "RDS CPU/여유 스토리지 경보를 생성한다."
  type        = bool
  default     = false
}

variable "data_alarm_actions" {
  description = "RDS 경보 알림 대상 SNS ARN 목록. enable_observability_pipeline이면 60-observability 경보 토픽이 더해진다. 빈 목록이면 콘솔 경보만 생성한다."
  type        = list(string)
  default     = []
}

variable "bastion_ami_id" {
  description = "00-bootstrap Image Builder 가 구운 Bastion AMI ID. scripts/bake_bastion_ami.py 가 출력한다."
  type        = string
  nullable    = false
  validation {
    condition     = can(regex("^ami-[0-9a-f]{8}([0-9a-f]{9})?$", var.bastion_ami_id))
    error_message = "ami- 로 시작하는 AMI ID 를 입력한다."
  }
}

variable "dns_zone_name" {
  description = "커스텀 도메인이 속한 Route53 퍼블릭 호스팅 존 이름. 비우면 DNS 레코드를 만들지 않는다"
  type        = string
  default     = ""
  nullable    = false

  validation {
    condition     = var.dns_zone_name == "" || can(regex("^[a-z0-9][a-z0-9.-]*[a-z0-9]$", var.dns_zone_name))
    error_message = "존 이름은 끝점 없는 도메인 이름이어야 한다."
  }
}

variable "dns_record_name" {
  description = "CloudFront를 가리킬 레코드 이름(FQDN). 비우면 DNS 레코드를 만들지 않는다"
  type        = string
  default     = ""
  nullable    = false

  validation {
    condition     = var.dns_record_name == "" || can(regex("^[a-z0-9][a-z0-9.-]*[a-z0-9]$", var.dns_record_name))
    error_message = "레코드 이름은 끝점 없는 FQDN이어야 한다."
  }
}

variable "enable_access_logs" {
  description = "CloudFront v2 access log를 S3로 전달한다. ALB 설정은 GitOps 소유다."
  type        = bool
  default     = true
}

variable "enable_waf_logging" {
  description = "WAF 요청 로그를 us-east-1 CloudWatch로 전달한다."
  type        = bool
  default     = true
}

variable "waf_log_retention_days" {
  description = "WAF 로그 보관 일수."
  type        = number
  default     = 30
}

variable "enable_app_s3_access" {
  description = "EKS와 OIDC Provider 생성 뒤 true. 기본값은 역할/클러스터 조회를 생성하지 않는다."
  type        = bool
  default     = false
}

variable "workload_s3_access" {
  description = "명시한 ServiceAccount별 X-ray 버킷 읽기/쓰기 경로. Kubernetes SA는 GitOps가 생성한다."
  type = map(object({
    namespace       = string
    service_account = string
    read_prefixes   = optional(set(string), [])
    write_prefixes  = optional(set(string), [])
  }))
  default = {}
  validation {
    condition = alltrue([
      for key, access in var.workload_s3_access :
      can(regex("^[a-z0-9][a-z0-9-]{0,23}$", key)) &&
      can(regex("^[a-z0-9]([-a-z0-9]*[a-z0-9])?$", access.namespace)) &&
      can(regex("^[a-z0-9]([-a-z0-9.]*[a-z0-9])?$", access.service_account)) &&
      length(setunion(access.read_prefixes, access.write_prefixes)) > 0 &&
      alltrue([for prefix in setunion(access.read_prefixes, access.write_prefixes) :
        endswith(prefix, "/") && !startswith(prefix, "/") &&
        !can(regex("[*?]", prefix)) && trimspace(prefix) == prefix
      ])
    ])
    error_message = "이름과 SA/namespace를 정확히 지정하고, prefix는 /로 끝나는 비어 있지 않은 상대 경로여야 한다. 와일드카드는 허용하지 않는다."
  }
}


variable "existing_rds_log_types" {
  description = "기존 RDS가 이미 생성한 로그 그룹만 import한다. 신규 환경은 빈 집합."
  type        = set(string)
  default     = []
  validation {
    condition     = alltrue([for kind in var.existing_rds_log_types : contains(["error", "slowquery"], kind)])
    error_message = "기존 RDS 로그 유형은 error 또는 slowquery다."
  }
}

# Main data-integration interfaces with established branch defaults.
variable "rds_parameter_group_family" {
  description = "RDS MySQL parameter family; must match the engine major/minor version."
  type        = string
  default     = "mysql8.4"
  nullable    = false

  validation {
    condition     = try(var.rds_parameter_group_family == "mysql${join(".", slice(split(".", var.rds_engine_version), 0, 2))}", false)
    error_message = "The RDS parameter family must match the MySQL engine major/minor version."
  }
}

variable "rds_db_name" {
  description = "Initial database name. Changes require a state/replacement and application contract review."
  type        = string
  default     = "bitcomputer"
  nullable    = false
}

variable "rds_master_username" {
  description = "RDS master username. Preserve the deployed value to avoid replacement."
  type        = string
  default     = "emr_admin"
  nullable    = false
}

variable "enable_bastion_cluster_access" {
  description = "EKS 생성 후 Bastion의 클러스터 접근 설정을 활성화"
  type        = bool
  default     = false
  nullable    = false
}

variable "enable_karpenter" {
  description = "EKS 생성 후 Karpenter 지원 AWS 리소스를 생성할지 여부"
  type        = bool
  default     = false
  nullable    = false
}

variable "enable_argocd_cluster_access" {
  description = "Argo CD Capability 생성 후 클러스터 배포 권한을 연결할지 여부"
  type        = bool
  default     = false
  nullable    = false
}

variable "enable_cloudfront" {
  description = "Private ALB 생성 후 CloudFront와 WAF를 생성할지 여부"
  type        = bool
  default     = false
  nullable    = false
}

variable "alb_arn" {
  description = "CloudFront VPC Origin으로 사용할 Internal ALB ARN"
  type        = string
  default     = ""
  nullable    = false
}

variable "manage_alb_ingress" {
  description = "CloudFront에서 ALB로 접근하는 규칙을 Terraform에서 관리할지 여부"
  type        = bool
  default     = false
  nullable    = false
}

variable "alb_security_group_id" {
  description = "Terraform이 CloudFront 접근 규칙을 추가할 ALB Security Group ID"
  type        = string
  default     = ""
  nullable    = false
}

variable "acm_certificate_arn" {
  description = "CloudFront Viewer용 us-east-1 ACM 인증서 ARN"
  type        = string
  default     = null
}

variable "rds_master_user_secret_kms_key_id" {
  description = "Optional CMK ARN for the RDS-managed password secret. null preserves the AWS-managed key. Existing secrets require separate migration review."
  type        = string
  default     = null
}

variable "domain_name" {
  description = "CloudFront 커스텀 도메인. 기본 도메인을 사용하면 빈 문자열"
  type        = string
  default     = ""
  nullable    = false
}

variable "efs_performance_mode" {
  description = "EFS performance mode; maxIO requires bursting throughput."
  type        = string
  default     = "generalPurpose"
  nullable    = false

  validation {
    condition     = contains(["generalPurpose", "maxIO"], var.efs_performance_mode) && (var.efs_performance_mode != "maxIO" || var.efs_throughput_mode == "bursting")
    error_message = "Use generalPurpose, or maxIO with bursting throughput."
  }
}

variable "efs_throughput_mode" {
  description = "EFS elastic or bursting throughput. Provisioned throughput is not configured by this module."
  type        = string
  default     = "elastic"
  nullable    = false

  validation {
    condition     = contains(["elastic", "bursting"], var.efs_throughput_mode)
    error_message = "efs_throughput_mode must be elastic or bursting."
  }
}

variable "datadog_external_id" {
  description = "Datadog AWS 통합(AP1)이 발급한 External ID. 비밀이 아니다. 비어 있으면 통합 역할을 만들지 않는다."
  type        = string
  default     = ""
  nullable    = false
}

variable "redis_apply_immediately" {
  description = <<-EOT
    Redis 변경을 정비 창을 기다리지 않고 즉시 적용한다. ElastiCache는 로그 전달 설정 변경에
    apply-immediately를 요구한다. slow-log를 켜는 apply에서만 deployment/prod.json에 true로
    넣고 다음 PR에서 지운다.
  EOT
  type        = bool
  default     = false
  nullable    = false
}

variable "import_session_manager_preferences" {
  description = "계정에 이미 있는 SSM-SessionManagerRunShell 문서를 인수한다. 콘솔에서 Session Manager 기본 설정을 저장한 적이 있으면 true. enable_observability_pipeline과 함께만 쓴다."
  type        = bool
  default     = false
  nullable    = false
}
