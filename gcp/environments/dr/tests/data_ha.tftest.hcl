mock_provider "google" {}

run "regional_sql_uses_distinct_zones" {
  command = plan
  module { source = "../../modules/30-sql" }
  variables {
    project_id        = "unit-test-project"
    name              = "emr-platform-dr"
    region            = "asia-northeast3"
    zone              = "asia-northeast3-a"
    network           = "projects/unit-test-project/global/networks/emr-platform-dr"
    psa_range_name    = "emr-platform-dr-psa"
    enabled           = true
    availability_type = "REGIONAL"
    primary_zone      = "asia-northeast3-a"
    secondary_zone    = "asia-northeast3-b"
  }
  assert {
    condition = (
      google_sql_database_instance.mysql[0].settings[0].availability_type == "REGIONAL" &&
      google_sql_database_instance.mysql[0].settings[0].location_preference[0].zone == "asia-northeast3-a" &&
      google_sql_database_instance.mysql[0].settings[0].location_preference[0].secondary_zone == "asia-northeast3-b"
    )
    error_message = "Cloud SQL HA는 서로 다른 zone을 사용해야 합니다."
  }
}

run "standard_redis_uses_distinct_zones" {
  command = plan
  module { source = "../../modules/65-redis" }
  variables {
    project_id     = "unit-test-project"
    name           = "emr-platform-dr"
    region         = "asia-northeast3"
    zone           = "asia-northeast3-a"
    network        = "projects/unit-test-project/global/networks/emr-platform-dr"
    psa_range_name = "emr-platform-dr-psa"
    enabled        = true
    tier           = "STANDARD_HA"
    primary_zone   = "asia-northeast3-a"
    secondary_zone = "asia-northeast3-b"
  }
  assert {
    condition = (
      google_redis_instance.cache[0].tier == "STANDARD_HA" &&
      google_redis_instance.cache[0].location_id == "asia-northeast3-a" &&
      google_redis_instance.cache[0].alternative_location_id == "asia-northeast3-b"
    )
    error_message = "Memorystore HA는 서로 다른 zone을 사용해야 합니다."
  }
}

run "regional_filestore_is_protected" {
  command = plan
  module { source = "../../modules/66-filestore" }
  variables {
    project_id     = "unit-test-project"
    name           = "emr-platform-dr"
    region         = "asia-northeast3"
    zone           = "asia-northeast3-a"
    network        = "projects/unit-test-project/global/networks/emr-platform-dr"
    psa_range_name = "emr-platform-dr-psa"
    client_cidrs   = ["10.80.0.0/20", "10.84.0.0/14"]
    admin_cidr     = "10.80.0.10/32"
    enabled        = true
    tier           = "REGIONAL"
    capacity_gb    = 1024
  }
  assert {
    condition = (
      google_filestore_instance.shared[0].location == "asia-northeast3" &&
      google_filestore_instance.shared[0].deletion_protection_enabled
    )
    error_message = "Filestore는 regional 배치와 삭제 보호를 사용해야 합니다."
  }
}
