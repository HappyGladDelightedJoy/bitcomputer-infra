# AZ 이름과 AZ ID 의 대응은 계정마다 다르다. 서울 계정의 흔한 대응(a=az1, b=az2, c=az3)을
# 기본으로 두고, 다른 대응은 run 에서 override_data 로 바꾼다.
mock_provider "aws" {
  mock_data "aws_region" {
    defaults = { name = "ap-northeast-2", region = "ap-northeast-2" }
  }
  mock_data "aws_availability_zones" {
    defaults = {
      names    = ["ap-northeast-2a", "ap-northeast-2b", "ap-northeast-2c", "ap-northeast-2d"]
      zone_ids = ["apne2-az1", "apne2-az2", "apne2-az3", "apne2-az4"]
    }
  }
}

variables {
  name_prefix                 = "emr-test"
  common_tags                 = { Environment = "test" }
  vpc_id                      = "vpc-0123456789abcdef0"
  private_app_subnet_ids      = ["subnet-aaaaaaaa", "subnet-bbbbbbbb", "subnet-cccccccc"]
  private_app_subnet_cidrs    = ["10.0.10.0/24", "10.0.11.0/24", "10.0.12.0/24"]
  private_app_subnet_azs      = ["ap-northeast-2a", "ap-northeast-2b", "ap-northeast-2c"]
  private_app_route_table_id  = "rtb-11111111"
  private_data_route_table_id = "rtb-22222222"
}

run "datadog_privatelink_is_absent_by_default" {
  command = plan
  module { source = "../../modules/15-vpc-endpoints" }
  variables { private_app_subnet_azs = [] }
  assert {
    condition = (
      length(aws_vpc_endpoint.datadog) == 0 &&
      length(aws_security_group.datadog_vpce) == 0 &&
      length(aws_vpc_security_group_ingress_rule.datadog_vpce_https) == 0 &&
      length(data.aws_availability_zones.current) == 0 &&
      length(aws_vpc_endpoint.interface) == 14 &&
      output.datadog_privatelink_security_group_id == null
    )
    error_message = "With the flag off, nothing Datadog-related may be planned or looked up."
  }
}

run "datadog_endpoints_reach_ap1_in_supported_zones_only" {
  command = plan
  module { source = "../../modules/15-vpc-endpoints" }
  variables { enable_datadog_privatelink = true }
  assert {
    condition = (
      toset(keys(aws_vpc_endpoint.datadog)) == toset(["api", "traces", "logs", "orchestrator"]) &&
      aws_vpc_endpoint.datadog["api"].service_name == "com.amazonaws.vpce.ap-northeast-1.vpce-svc-008cd79a7a09e0a1e" &&
      aws_vpc_endpoint.datadog["traces"].service_name == "com.amazonaws.vpce.ap-northeast-1.vpce-svc-0a5d94b2e8f6e70fc" &&
      aws_vpc_endpoint.datadog["logs"].service_name == "com.amazonaws.vpce.ap-northeast-1.vpce-svc-08799aabff1cfd8a3" &&
      try(aws_vpc_endpoint.datadog["orchestrator"].service_name, "") == "com.amazonaws.vpce.ap-northeast-1.vpce-svc-03ffd8d552f0d957d" &&
      alltrue([for endpoint in aws_vpc_endpoint.datadog :
        endpoint.service_region == "ap-northeast-1" &&
        endpoint.vpc_endpoint_type == "Interface" &&
        endpoint.private_dns_enabled &&
        endpoint.subnet_ids == toset(["subnet-aaaaaaaa", "subnet-cccccccc"])
      ])
    )
    error_message = "Datadog endpoints must use AP1's Tokyo services with private DNS, only in apne2-az1/az3 subnets."
  }
  assert {
    condition = (
      aws_security_group.datadog_vpce[0].name == "emr-test-datadog-vpce" &&
      length(aws_security_group.datadog_vpce[0].egress) == 0 &&
      toset([for rule in aws_vpc_security_group_ingress_rule.datadog_vpce_https : rule.cidr_ipv4]) == toset(var.private_app_subnet_cidrs) &&
      alltrue([for rule in aws_vpc_security_group_ingress_rule.datadog_vpce_https :
        rule.from_port == 443 && rule.to_port == 443 && rule.ip_protocol == "tcp"
      ])
    )
    error_message = "Datadog endpoints need their own SG that allows only HTTPS from the app subnets."
  }
}

run "subnet_choice_follows_zone_ids_not_letters" {
  command = plan
  module { source = "../../modules/15-vpc-endpoints" }
  variables { enable_datadog_privatelink = true }
  override_data {
    target = data.aws_availability_zones.current[0]
    values = {
      names    = ["ap-northeast-2a", "ap-northeast-2b", "ap-northeast-2c", "ap-northeast-2d"]
      zone_ids = ["apne2-az2", "apne2-az3", "apne2-az4", "apne2-az1"]
    }
  }
  assert {
    condition     = tolist(output.datadog_privatelink_subnet_ids) == tolist(["subnet-bbbbbbbb"])
    error_message = "Only the subnet whose AZ ID supports cross-region PrivateLink may be chosen."
  }
}

# expect_failures 는 자원 단위라 어느 precondition 이 깨졌는지 구분하지 못한다. 그래서
# run 마다 조건 하나만 깨지는 입력을 둔다 - 한쪽 조건을 지우면 그 run 이 실패한다.

# a 는 지원 AZ(az1)라 서브넷이 하나 남는다. c 만 조회되지 않는다.
run "unresolvable_zone_names_are_refused" {
  command = plan
  module { source = "../../modules/15-vpc-endpoints" }
  variables { enable_datadog_privatelink = true }
  override_data {
    target = data.aws_availability_zones.current[0]
    values = {
      names    = ["ap-northeast-2a", "ap-northeast-2b"]
      zone_ids = ["apne2-az1", "apne2-az2"]
    }
  }
  expect_failures = [aws_vpc_endpoint.datadog]
}

# a·b·c 가 모두 조회되지만 어느 것도 지원 AZ ID(az1·az3)가 아니다. 서울 AZ 는 넷뿐이라
# 서로 다른 이름 셋을 모두 미지원으로 만들 수 없어, c 에는 지원 목록에 없는 가상의 az5 를 준다.
run "zones_without_cross_region_support_are_refused" {
  command = plan
  module { source = "../../modules/15-vpc-endpoints" }
  variables { enable_datadog_privatelink = true }
  override_data {
    target = data.aws_availability_zones.current[0]
    values = {
      names    = ["ap-northeast-2a", "ap-northeast-2b", "ap-northeast-2c", "ap-northeast-2d"]
      zone_ids = ["apne2-az2", "apne2-az4", "apne2-az5", "apne2-az1"]
    }
  }
  expect_failures = [aws_vpc_endpoint.datadog]
}

run "enabling_without_az_names_is_rejected" {
  command = plan
  module { source = "../../modules/15-vpc-endpoints" }
  variables {
    enable_datadog_privatelink = true
    private_app_subnet_azs     = []
  }
  expect_failures = [var.private_app_subnet_azs]
}
