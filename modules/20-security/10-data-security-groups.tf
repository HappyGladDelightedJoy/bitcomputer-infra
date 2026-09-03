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

  # 데이터 서비스가 새로운 연결을 시작하지 못하도록 별도 Egress Rule을 만들지 않는다.
  # 허용된 요청의 응답 트래픽은 Security Group의 Stateful 동작으로 통과
  egress = []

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
