variable "enabled" { type = bool }
variable "repository_enabled" { type = bool }
variable "project_id" { type = string }
variable "region" { type = string }
variable "name" { type = string }
variable "repository_url" { type = string }
variable "repository_name" { type = string }
variable "enable_workload_identity_bindings" { type = bool }
variable "kubernetes_service_account" { type = string }
variable "repository_names" {
  type = object({ images = string, mirror = string, charts = string })
}
