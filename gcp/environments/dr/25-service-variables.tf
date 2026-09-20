variable "service_domain" {
  type        = string
  default     = null
  description = "수동 DNS 전환에 사용할 서비스 도메인. null이면 HTTPS 진입점 준비를 생략합니다."
  validation {
    condition     = var.service_domain == null || can(regex("^[a-z0-9][a-z0-9.-]*\\.[a-z]{2,}$", var.service_domain))
    error_message = "와일드카드나 URL이 아닌 소문자 도메인이 필요합니다."
  }
}
