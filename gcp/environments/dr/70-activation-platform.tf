module "platform" {
  source                  = "../../modules/40-platform"
  app_cidr                = var.app_cidr
  bastion_enabled         = var.bastion_enabled
  bastion_image           = var.bastion_image
  bastion_machine_type    = var.bastion_machine_type
  bastion_network_tag     = module.network.bastion_network_tag
  bastion_service_account = module.security.service_account_emails["bastion"]
  name                    = local.name_prefix
  edge_enabled            = var.edge_enabled
  certificate_enabled     = var.certificate_enabled
  project_id              = var.project_id
  region                  = var.region
  subnetwork              = module.network.subnetwork
  zone                    = var.zone
  service_domain          = var.service_domain
  waf_preview             = var.waf_preview
  waf_sensitivity         = var.waf_sensitivity
}

module "bastion_access" {
  source           = "../../modules/20-security/instance-access"
  bastion_name     = "${local.name_prefix}-bastion"
  enabled          = var.bastion_enabled
  operator_members = var.operator_members
  project_id       = var.project_id
  zone             = var.zone
  region           = var.region
  depends_on       = [module.platform]
}
