variable "name_prefix" {
  description = "관측 리소스 이름에 사용할 <project>-<environment> 접두사"
  type        = string
  nullable    = false

  validation {
    condition     = trimspace(var.name_prefix) != ""
    error_message = "name_prefix는 빈 문자열일 수 없다."
  }
}

variable "enable_sanitized_edge_logs" {
  description = "Explicit opt-in only: send allowlisted CloudFront/WAF summaries to Datadog; raw logs remain in AWS."
  type        = bool
  default     = false
  nullable    = false
  validation {
    condition = !var.enable_sanitized_edge_logs || (
      var.enable_observability_pipeline &&
      var.edge_cloudfront_delivery_source_name != null &&
      var.edge_waf_log_group_name != null &&
      try(trimspace(var.common_tags["Environment"]) != "", false)
    )
    error_message = "Sanitized edge forwarding requires observability, the existing CloudFront delivery source and WAF log group, and a nonempty common_tags.Environment."
  }
}

variable "edge_cloudfront_delivery_source_name" {
  description = "Existing 40-platform CloudFront v2 source name. No replacement source is created."
  type        = string
  default     = null
}

variable "edge_waf_log_group_name" {
  description = "Existing 20-security WAF log group in us-east-1; its raw storage/redaction settings are preserved."
  type        = string
  default     = null
}

variable "common_tags" {
  description = "Root Module에서 전달하는 공통 AWS 태그"
  type        = map(string)
  nullable    = false
}

variable "cluster_name" {
  description = "eksctl로 생성한 EKS Cluster 이름. 컨트롤 플레인 로그 그룹 /aws/eks/<이름>/cluster 를 찾는다"
  type        = string
  nullable    = false
}

variable "secret_path_prefix" {
  description = "손으로 값을 넣는 시크릿의 경로 접두사. <project>/<environment> (예: emr-platform/prod)"
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^[A-Za-z0-9][A-Za-z0-9-]*/[a-z]+$", var.secret_path_prefix))
    error_message = "secret_path_prefix는 <project>/<environment> 형식이어야 한다."
  }
}

variable "enable_observability_pipeline" {
  description = "Metric Streams·Firehose(서울·us-east-1)·로그 메트릭 필터·경보·빈 시크릿·Datadog 통합 역할을 만든다"
  type        = bool
  default     = false
  nullable    = false
}

variable "enable_cluster_log_filters" {
  description = "EKS 컨트롤 플레인 로그 그룹에 필터·경보·쿼리를 붙인다. 클러스터가 있어야 해서 클러스터 단계에서만 켠다"
  type        = bool
  default     = false
  nullable    = false

  validation {
    condition     = !var.enable_cluster_log_filters || var.enable_observability_pipeline
    error_message = "enable_cluster_log_filters는 enable_observability_pipeline이 켜져 있을 때만 켤 수 있다."
  }
}

variable "logs_bucket_arn" {
  description = "Firehose 전달 실패분을 받는 30-data 로그 버킷 ARN"
  type        = string
  nullable    = false
}

variable "log_group_names" {
  description = "필터·쿼리를 붙일 로그 그룹 이름. null 인 항목은 건너뛴다"
  type = object({
    cloudtrail    = optional(string)
    vpc_flow      = optional(string)
    rds_error     = optional(string)
    rds_slowquery = optional(string)
    mq_general    = optional(string)
    redis_slow    = optional(string)
  })
  default  = {}
  nullable = false
}

variable "datadog_aws_account_id" {
  description = "Datadog AP1 사이트가 AssumeRole 에 쓰는 AWS 계정"
  type        = string
  default     = "417141415827"
  nullable    = false

  validation {
    condition     = can(regex("^[0-9]{12}$", var.datadog_aws_account_id))
    error_message = "datadog_aws_account_id는 12자리 AWS 계정 ID여야 한다."
  }
}

variable "datadog_external_id" {
  description = "Datadog AWS 통합 페이지가 발급한 External ID. 비어 있으면 통합 역할을 만들지 않는다"
  type        = string
  default     = ""
  nullable    = false

  validation {
    condition     = var.datadog_external_id == "" || (length(var.datadog_external_id) >= 2 && length(var.datadog_external_id) <= 1224 && can(regex("^[A-Za-z0-9+=,.@:/_-]+$", var.datadog_external_id)))
    error_message = "datadog_external_id는 STS External ID 형식이어야 한다."
  }
}

variable "datadog_metrics_intake_url" {
  description = "Firehose HTTP endpoint. Datadog metrics - AP1"
  type        = string
  default     = "https://awsmetrics-intake.ap1.datadoghq.com/api/v2/awsmetrics?dd-protocol=aws-kinesis-firehose"
  nullable    = false

  validation {
    condition     = startswith(var.datadog_metrics_intake_url, "https://awsmetrics-intake.")
    error_message = "datadog_metrics_intake_url은 Datadog awsmetrics-intake HTTPS 주소여야 한다."
  }
}

variable "eks_authenticator_failure_pattern" {
  description = "aws-iam-authenticator 인증 실패 줄을 세는 필터. 실제 로그로 확인하기 전까지 임시값이다"
  type        = string
  default     = "\"access denied\""
  nullable    = false
}

variable "firehose_log_retention_days" {
  description = "Firehose 전달 오류 로그 보관 일수"
  type        = number
  default     = 14
  nullable    = false
}

variable "firehose_freshness_threshold_seconds" {
  description = "DeliveryToHttpEndpoint.DataFreshness 경보 임계값(초)"
  type        = number
  default     = 900
  nullable    = false
}

variable "eks_audit_forbidden_threshold" {
  description = "5분 동안 EKS audit 403 이 이 값을 넘으면 경보"
  type        = number
  default     = 50
  nullable    = false
}

variable "cloudtrail_access_denied_threshold" {
  description = "5분 동안 CloudTrail AccessDenied 가 이 값을 넘으면 경보"
  type        = number
  default     = 20
  nullable    = false
}
