# Datadog AP1 PrivateLink 교차 리전 Interface Endpoint
#
# Datadog AP1 은 Endpoint 서비스를 ap-northeast-1 에만 둔다. service_region 으로 도쿄 서비스에
# 붙고, 아래에 지정한 수신 호스트만 Private DNS 로 이 VPC 의 Endpoint 사설 IP 로 풀린다.
# 교차 리전 Endpoint 는 CloudWatch 지표(PacketsDropped 등)를 내지 않는다.

# 교차 리전 PrivateLink 는 apne2-az2·apne2-az4 에서 지원하지 않는다.
# AZ 이름(a·b·c)과 AZ ID 의 대응은 계정마다 달라 이름으로 고정하지 않고 조회한다.
data "aws_availability_zones" "current" {
  count = var.enable_datadog_privatelink ? 1 : 0
}

locals {
  datadog_service_region = "ap-northeast-1"

  # AWS 문서의 교차 리전 미지원 AZ(apne2-az2, apne2-az4)를 뺀 서울 AZ ID
  datadog_supported_zone_ids = toset(["apne2-az1", "apne2-az3"])

  # OTel Collector datadog exporter 가 site=ap1.datadoghq.com 으로 쓰는 호스트만 둔다.
  # metrics 는 api 호스트로 간다. Agent 전용 호스트(metrics.agent, agent-http-intake)는 만들지 않는다.
  datadog_privatelink_services = {
    api = {
      service_name = "com.amazonaws.vpce.ap-northeast-1.vpce-svc-008cd79a7a09e0a1e" # api.ap1.datadoghq.com
    }
    traces = {
      service_name = "com.amazonaws.vpce.ap-northeast-1.vpce-svc-0a5d94b2e8f6e70fc" # trace.agent.ap1.datadoghq.com
    }
    logs = {
      service_name = "com.amazonaws.vpce.ap-northeast-1.vpce-svc-08799aabff1cfd8a3" # http-intake.logs.ap1.datadoghq.com
    }
    orchestrator = {
      service_name = "com.amazonaws.vpce.ap-northeast-1.vpce-svc-03ffd8d552f0d957d" # orchestrator.ap1.datadoghq.com
    }
  }

  zone_id_by_az_name = var.enable_datadog_privatelink ? zipmap(
    data.aws_availability_zones.current[0].names,
    data.aws_availability_zones.current[0].zone_ids,
  ) : {}

  datadog_privatelink_subnet_ids = var.enable_datadog_privatelink ? [
    for index, az in var.private_app_subnet_azs : var.private_app_subnet_ids[index]
    if contains(local.datadog_supported_zone_ids, lookup(local.zone_id_by_az_name, az, ""))
  ] : []
}

resource "aws_vpc_endpoint" "datadog" {
  for_each = var.enable_datadog_privatelink ? local.datadog_privatelink_services : {}

  vpc_id              = var.vpc_id
  service_name        = each.value.service_name
  service_region      = local.datadog_service_region
  vpc_endpoint_type   = "Interface"
  private_dns_enabled = true

  subnet_ids = local.datadog_privatelink_subnet_ids

  security_group_ids = [
    aws_security_group.datadog_vpce[0].id,
  ]

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-datadog-${each.key}-endpoint"
  })

  lifecycle {
    precondition {
      condition = alltrue([
        for az in var.private_app_subnet_azs : contains(keys(local.zone_id_by_az_name), az)
      ])
      error_message = "private_app_subnet_azs에 이 리전에서 조회되지 않는 AZ 이름이 있다."
    }
    precondition {
      condition     = length(local.datadog_privatelink_subnet_ids) > 0
      error_message = "Private App Subnet 중 교차 리전 PrivateLink 를 지원하는 AZ(apne2-az1·apne2-az3)에 있는 것이 없다."
    }
  }
}
