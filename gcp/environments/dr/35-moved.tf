# Preserve existing state addresses, including all count/for_each instances.

moved {
  from = google_service_account.workload
  to   = module.security.google_service_account.workload
}

moved {
  from = google_project_iam_member.bastion
  to   = module.security.google_project_iam_member.bastion
}

moved {
  from = google_project_iam_member.node
  to   = module.security.google_project_iam_member.node
}

moved {
  from = google_service_account_iam_member.bastion_node_act_as
  to   = module.security.google_service_account_iam_member.bastion_node_act_as
}

moved {
  from = google_service_account_iam_member.operator_act_as
  to   = module.security.google_service_account_iam_member.operator_act_as
}

moved {
  from = google_project_iam_member.operator_viewer
  to   = module.security.google_project_iam_member.operator_viewer
}

moved {
  from = google_storage_bucket_iam_member.tools
  to   = module.security.google_storage_bucket_iam_member.tools
}

moved {
  from = google_artifact_registry_repository_iam_member.read
  to   = module.security.google_artifact_registry_repository_iam_member.read
}

moved {
  from = google_service_account_iam_member.workload_identity
  to   = module.security.google_service_account_iam_member.workload_identity
}

moved {
  from = google_compute_instance_iam_member.oslogin
  to   = module.bastion_access.google_compute_instance_iam_member.oslogin
}

moved {
  from = google_iap_tunnel_instance_iam_member.ssh
  to   = module.bastion_access.google_iap_tunnel_instance_iam_member.ssh
}

moved {
  from = google_compute_address.bastion
  to   = module.platform.google_compute_address.bastion
}

moved {
  from = google_compute_instance.bastion
  to   = module.platform.google_compute_instance.bastion
}

moved {
  from = google_storage_bucket.app
  to   = module.app.google_storage_bucket.app
}

moved {
  from = google_storage_bucket_iam_member.app
  to   = module.app.google_storage_bucket_iam_member.app
}

moved {
  from = google_secret_manager_secret.app
  to   = module.app.google_secret_manager_secret.app
}

moved {
  from = google_secret_manager_secret_iam_member.read
  to   = module.app.google_secret_manager_secret_iam_member.read
}

moved {
  from = module.data.google_sql_database_instance.mysql
  to   = module.sql.google_sql_database_instance.mysql
}

moved {
  from = module.data.google_sql_database.mysql
  to   = module.sql.google_sql_database.mysql
}

moved {
  from = module.data.google_redis_instance.cache
  to   = module.redis.google_redis_instance.cache
}

moved {
  from = module.data.google_filestore_instance.shared
  to   = module.filestore.google_filestore_instance.shared
}
