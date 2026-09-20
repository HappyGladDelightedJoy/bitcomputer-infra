mock_provider "google" {}
variables {
  project_id           = "unit-test-project"
  name                 = "test-dr"
  region               = "asia-northeast3"
  zone                 = "asia-northeast3-a"
  network              = "projects/unit-test-project/global/networks/test-dr-vpc"
  psa_range_name       = "test-dr-psa"
  client_cidrs         = ["10.80.0.0/20"]
  filestore_admin_cidr = "10.80.0.2/32"
}
run "ha_primary" {
  command = plan
  module { source = "../../modules/30-data" }
  variables { sql_enabled = true }
  assert {
    condition     = length(google_sql_database_instance.mysql[0].settings[0].maintenance_window) == 1
    error_message = "Primary maintenance settings must remain configured."
  }
  assert {
    condition     = google_sql_database_instance.mysql[0].settings[0].availability_type == "REGIONAL"
    error_message = "New SQL must survive a zone outage."
  }
  assert {
    condition     = try(google_sql_database_instance.mysql[0].settings[0].location_preference[0].zone == "asia-northeast3-a" && google_sql_database_instance.mysql[0].settings[0].location_preference[0].secondary_zone == "asia-northeast3-b", false)
    error_message = "SQL primary and standby must use different zones."
  }
}
run "ha_replica" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    sql_enabled          = true
    sql_role             = "replica"
    external_source      = { host = "10.20.0.10", username = "replicator" }
    replication_password = "TEST-ONLY"
  }
  assert {
    condition     = google_sql_database_instance.mysql[0].settings[0].availability_type == "REGIONAL" && google_sql_database_instance.mysql[0].master_instance_name == "test-dr-external-source"
    error_message = "External replica must be HA at creation."
  }
  assert {
    condition     = length(google_sql_database_instance.mysql[0].settings[0].maintenance_window) == 0
    error_message = "Cloud SQL rejects maintenance_window during replica creation."
  }
}
run "ha_storage" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    redis_enabled     = true
    filestore_enabled = true
  }
  assert {
    condition     = google_redis_instance.cache[0].tier == "STANDARD_HA" && google_redis_instance.cache[0].location_id == "asia-northeast3-a" && google_redis_instance.cache[0].alternative_location_id == "asia-northeast3-b"
    error_message = "Redis must use two zones."
  }
  assert {
    condition     = google_filestore_instance.shared[0].tier == "REGIONAL" && google_filestore_instance.shared[0].location == "asia-northeast3"
    error_message = "Regional Filestore uses the region, not a zone."
  }
}

run "below_min" {
  command = plan
  module { source = "../../modules/30-data" }
  variables { filestore_capacity_gb = 1023 }
  expect_failures = [var.filestore_capacity_gb]
}

run "lower_step" {
  command = plan
  module { source = "../../modules/30-data" }
  variables { filestore_capacity_gb = 1100 }
  expect_failures = [var.filestore_capacity_gb]
}

run "band_gap" {
  command = plan
  module { source = "../../modules/30-data" }
  variables { filestore_capacity_gb = 10000 }
  expect_failures = [var.filestore_capacity_gb]
}

run "upper_step" {
  command = plan
  module { source = "../../modules/30-data" }
  variables { filestore_capacity_gb = 11008 }
  expect_failures = [var.filestore_capacity_gb]
}

run "above_max" {
  command = plan
  module { source = "../../modules/30-data" }
  variables { filestore_capacity_gb = 104960 }
  expect_failures = [var.filestore_capacity_gb]
}

run "explicit_legacy_poc" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    sql_enabled           = true
    redis_enabled         = true
    filestore_enabled     = true
    sql_availability_type = "ZONAL"
    redis_tier            = "BASIC"
    filestore_tier        = "BASIC_HDD"
    filestore_capacity_gb = 1025
  }
  assert {
    condition     = google_sql_database_instance.mysql[0].settings[0].availability_type == "ZONAL" && google_redis_instance.cache[0].tier == "BASIC" && google_filestore_instance.shared[0].tier == "BASIC_HDD" && google_filestore_instance.shared[0].location == "asia-northeast3-a" && google_filestore_instance.shared[0].file_shares[0].capacity_gb == 1025
    error_message = "Explicit old PoC settings and Basic 1 GiB increments must remain valid."
  }
}
run "custom_secondary_zone" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    sql_enabled    = true
    redis_enabled  = true
    zone           = "asia-northeast3-b"
    secondary_zone = "asia-northeast3-c"
  }
  assert {
    condition     = google_sql_database_instance.mysql[0].settings[0].location_preference[0].secondary_zone == "asia-northeast3-c" && google_redis_instance.cache[0].alternative_location_id == "asia-northeast3-c"
    error_message = "Explicit secondary placement must reach both services."
  }
}
run "default_secondary_for_non_a" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    redis_enabled = true
    zone          = "asia-northeast3-b"
  }
  assert {
    condition     = google_redis_instance.cache[0].alternative_location_id == "asia-northeast3-a"
    error_message = "Default secondary must differ when primary is b."
  }
}
run "lower_max" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    filestore_enabled     = true
    filestore_capacity_gb = 9984
  }
  assert {
    condition     = google_filestore_instance.shared[0].file_shares[0].capacity_gb == 9984
    error_message = "Regional boundary capacity must reach the resource."
  }
}
run "upper_min" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    filestore_enabled     = true
    filestore_capacity_gb = 10240
  }
  assert {
    condition     = google_filestore_instance.shared[0].file_shares[0].capacity_gb == 10240
    error_message = "Regional boundary capacity must reach the resource."
  }
}
run "upper_max" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    filestore_enabled     = true
    filestore_capacity_gb = 102400
  }
  assert {
    condition     = google_filestore_instance.shared[0].file_shares[0].capacity_gb == 102400
    error_message = "Regional boundary capacity must reach the resource."
  }
}
run "same_zone" {
  command = plan
  module { source = "../../modules/30-data" }
  variables { secondary_zone = "asia-northeast3-a" }
  expect_failures = [var.secondary_zone]
}
run "foreign_zone" {
  command = plan
  module { source = "../../modules/30-data" }
  variables { secondary_zone = "asia-northeast1-b" }
  expect_failures = [var.secondary_zone]
}
run "bad_sql_ha" {
  command = plan
  module { source = "../../modules/30-data" }
  variables { sql_availability_type = "INVALID" }
  expect_failures = [var.sql_availability_type]
}
run "bad_redis_tier" {
  command = plan
  module { source = "../../modules/30-data" }
  variables { redis_tier = "INVALID" }
  expect_failures = [var.redis_tier]
}
run "existing_basic_redis_can_preserve_its_original_zone" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    redis_enabled      = true
    redis_tier         = "BASIC"
    redis_primary_zone = "asia-northeast3-c"
  }
  assert {
    condition     = google_redis_instance.cache[0].location_id == "asia-northeast3-c" && google_redis_instance.cache[0].tier == "BASIC"
    error_message = "An existing BASIC instance must not be replaced by forcing the Bastion zone."
  }
}
run "existing_zonal_sql_can_preserve_its_original_zone" {
  command = plan
  module { source = "../../modules/30-data" }
  variables {
    sql_enabled           = true
    sql_availability_type = "ZONAL"
    sql_primary_zone      = "asia-northeast3-c"
  }
  assert {
    condition     = one(one(google_sql_database_instance.mysql[0].settings).location_preference).zone == "asia-northeast3-c"
    error_message = "Adding VPN must not relocate the existing application database."
  }
}
