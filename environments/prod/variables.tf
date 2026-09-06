variable "project_name" {
  description = "모든 자원 이름과 태그의 접두사."
  type        = string
  default     = "emr-platform"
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

variable "cluster_name" {
  description = <<-EOT
    eksctl 이 만들 EKS 클러스터 이름.

    10-network 의 서브넷 태그(kubernetes.io/cluster/<이름>, karpenter.sh/discovery),
    45-karpenter 의 OIDC 조회·인터럽션 큐 이름, eksctl/cluster-prod.yaml 의
    metadata.name 이 전부 이 값과 같아야 한다.
  EOT
  type        = string
  default     = "emr-platform-prod"
}

variable "enable_karpenter" {
  description = <<-EOT
    45-karpenter 모듈 전체를 켤지 여부. 기본 false.

    eksctl 로 클러스터를 만들기 전(1차 apply)에는 OIDC Provider 를 조회할
    대상이 없어 반드시 false 여야 한다. 클러스터 생성 후 2차 apply 에서
    true 로 바꾼다 - 3 단계 apply 순서는 루트 README 를 본다.
  EOT
  type        = bool
  default     = false
}

variable "enable_cloudfront" {
  description = <<-EOT
    40-platform 의 CloudFront 배포를 켤지 여부. 기본 false.

    CloudFront VPC Origin 이 가리킬 Internal ALB 는 Gateway API 컨트롤러가
    클러스터 안에서 만든다. ALB 가 생긴 뒤에야 alb_arn 과 함께 켤 수 있다
    (3 단계 apply 의 마지막 단계).
  EOT
  type        = bool
  default     = false
}

variable "alb_arn" {
  description = "CloudFront VPC Origin 이 가리킬 Internal ALB ARN. enable_cloudfront=true 면 필수"
  type        = string
  default     = ""
}

variable "domain_name" {
  description = <<-EOT
    CloudFront·ACM 에 붙일 커스텀 도메인. 비어 있으면(기본값) ACM 인증서를
    만들지 않고, CloudFront 는 기본 도메인(*.cloudfront.net)만 쓴다.

    Route53 레코드는 만들지 않는다 - ACM 검증 CNAME 은 output 으로만 나가고,
    실제 DNS 등록은 운영자가 손으로 한다(20-security 모듈 README 참고).
  EOT
  type        = string
  default     = ""
}

variable "enable_argocd_cluster_access" {
  description = <<-EOT
    47-argocd 의 access entry 정책 부착을 켤지 여부. 기본 false.

    Argo CD capability 의 access entry 는 `eksctl create capability` 가 만든다.
    capability 가 ACTIVE 가 된 뒤 true 로 바꿔 apply 한다 - 그 전엔 붙일
    access entry 가 없어 실패한다. 3 단계 apply 의 2차(enable_karpenter) 와
    같은 apply 에 넣어도 되지만 capability 생성이 그 사이에 끝나 있어야 한다.
  EOT
  type        = bool
  default     = false
}

variable "enable_bastion_cluster_access" {
  description = <<-EOT
    Bastion 역할에 EKS access entry(ClusterAdmin)를 붙일지 여부. 기본 false.
    클러스터 생성 뒤 2차 apply 에서 enable_karpenter 와 함께 true. 없으면 Bastion
    의 kubectl 이 Unauthorized 다.
  EOT
  type        = bool
  default     = false
}

variable "enable_cloudwatch_observability" {
  description = <<-EOT
    CloudWatch Container Insights 준비. true 면 15-vpc-endpoints 가 `monitoring`
    엔드포인트를, 45-karpenter 가 노드 역할에 CloudWatchAgentServerPolicy 를 더한다.
    애드온 자체(amazon-cloudwatch-observability)는 eksctl/cluster-prod.yaml 의
    주석을 풀어 켠다. 기본 false - 로그·모니터링은 이번 범위 밖.
  EOT
  type        = bool
  default     = false
}
