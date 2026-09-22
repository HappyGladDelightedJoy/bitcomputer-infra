locals {
  data_security_groups = {
    rds = {
      port        = 3306
      description = "RDS MySQL"
    }
    elasticache = {
      port        = 6379
      description = "ElastiCache Redis"
    }
    amazonmq = {
      port        = 5671
      description = "AmazonMQ RabbitMQ TLS"
    }
    efs = {
      port        = 2049
      description = "EFS NFS"
    }
  }

  data_security_group_ingress_rules = {
    for pair in setproduct(
      keys(local.data_security_groups),
      var.private_app_subnet_cidrs
      ) : "${pair[0]}:${pair[1]}" => {
      service = pair[0]
      cidr    = pair[1]
    }
  }
}

resource "aws_security_group" "data" {
  for_each = local.data_security_groups

  name        = "${var.name_prefix}-${each.key}-sg"
  description = "${each.value.description} Security Group"
  vpc_id      = var.vpc_id

  # 데이터 SG에는 별도의 Egress Rule을 생성하지 않는다.
  # AWS Provider는 VPC Security Group 생성 시 AWS 기본 Allow-All Egress를 제거한다.

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-${each.key}-sg"
  })
}

resource "aws_vpc_security_group_ingress_rule" "data_from_private_app" {
  for_each = local.data_security_group_ingress_rules

  security_group_id = aws_security_group.data[each.value.service].id
  description       = "${local.data_security_groups[each.value.service].description} from Private App Subnet ${each.value.cidr}"

  cidr_ipv4   = each.value.cidr
  from_port   = local.data_security_groups[each.value.service].port
  to_port     = local.data_security_groups[each.value.service].port
  ip_protocol = "tcp"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-${each.value.service}-${replace(each.value.cidr, "/", "-")}"
  })
}
resource "aws_vpc_security_group_ingress_rule" "rds_replication" {
  for_each          = var.rds_replication_cidrs
  security_group_id = aws_security_group.data["rds"].id
  description       = "Private Cloud SQL replication"
  cidr_ipv4         = each.value
  from_port         = 3306
  to_port           = 3306
  ip_protocol       = "tcp"
  tags              = var.common_tags
}

resource "aws_vpc_security_group_ingress_rule" "efs_failback" {
  for_each          = var.efs_failback_cidrs
  security_group_id = aws_security_group.data["efs"].id
  description       = "GCP Filestore failback copy"
  cidr_ipv4         = each.value
  from_port         = 2049
  to_port           = 2049
  ip_protocol       = "tcp"
  tags              = var.common_tags
}
