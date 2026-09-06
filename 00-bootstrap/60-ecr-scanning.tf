# ECR 취약점 스캔 - 레지스트리 수준 enhanced scanning(Amazon Inspector).
#
# scan-on-push(basic)는 push 시점 한 번만 본다. 미러 이미지(emr/mirror/*)는
# 업스트림 패치를 자동으로 따라오지 않으므로, 이미 올라간 이미지에서 새 CVE 가
# 나오는 것을 잡으려면 **지속 스캔(CONTINUOUS_SCAN)** 이어야 한다. 이게 미러
# 갱신 정책(gitops README "미러 이미지 갱신")의 "낡음 감지" 수단이다.
#
# 계정·리전 단위 설정이라 저장소마다 image_scanning_configuration 을 둘 필요가
# 없다. Inspector 과금은 스캔된 이미지 수 기준이다.
resource "aws_ecr_registry_scanning_configuration" "this" {
  scan_type = "ENHANCED"

  rule {
    scan_frequency = "CONTINUOUS_SCAN"

    repository_filter {
      filter      = "*"
      filter_type = "WILDCARD"
    }
  }
}
