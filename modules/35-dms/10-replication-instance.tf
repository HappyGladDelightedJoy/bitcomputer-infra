resource "aws_dms_replication_subnet_group" "failback" {
  count                                = var.enabled ? 1 : 0
  replication_subnet_group_description = "${var.name_prefix} GCP failback"
  replication_subnet_group_id          = "${var.name_prefix}-gcp-failback"
  subnet_ids                           = var.subnet_ids
  tags                                 = var.common_tags
}

resource "aws_security_group" "failback" {
  count       = var.enabled ? 1 : 0
  name        = "${var.name_prefix}-dms-failback-sg"
  description = "AWS DMS GCP to RDS failback"
  vpc_id      = var.vpc_id
  tags        = var.common_tags
}

resource "aws_vpc_security_group_egress_rule" "cloud_sql" {
  for_each          = var.enabled ? var.source_cidrs : []
  security_group_id = aws_security_group.failback[0].id
  cidr_ipv4         = each.value
  from_port         = 3306
  to_port           = 3306
  ip_protocol       = "tcp"
  description       = "Cloud SQL over HA VPN"
}

resource "aws_vpc_security_group_egress_rule" "rds" {
  count                        = var.enabled ? 1 : 0
  security_group_id            = aws_security_group.failback[0].id
  referenced_security_group_id = var.target_rds_security_group_id
  from_port                    = 3306
  to_port                      = 3306
  ip_protocol                  = "tcp"
  description                  = "Failback target RDS"
}

resource "aws_vpc_security_group_ingress_rule" "rds_from_dms" {
  count                        = var.enabled ? 1 : 0
  security_group_id            = var.target_rds_security_group_id
  referenced_security_group_id = aws_security_group.failback[0].id
  from_port                    = 3306
  to_port                      = 3306
  ip_protocol                  = "tcp"
  description                  = "AWS DMS failback"
}

resource "aws_dms_replication_instance" "failback" {
  count                       = var.enabled ? 1 : 0
  replication_instance_id     = "${var.name_prefix}-gcp-failback"
  replication_instance_class  = var.replication_instance_class
  allocated_storage           = var.allocated_storage
  multi_az                    = var.multi_az
  publicly_accessible         = false
  auto_minor_version_upgrade  = true
  apply_immediately           = false
  replication_subnet_group_id = aws_dms_replication_subnet_group.failback[0].id
  vpc_security_group_ids      = [aws_security_group.failback[0].id]
  tags                        = var.common_tags

  depends_on = [aws_iam_role_policy_attachment.vpc]

  lifecycle { prevent_destroy = true }
}
