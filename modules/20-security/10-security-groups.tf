# RDS · ElastiCache · AmazonMQ · EFS가 공유하는 Security Group
#
# 자원별로 SG를 나누지 않는다. 넷 다 소스가 Private App Subnet 셋으로 동일하고,
# 자원마다 SG를 쪼개도 소스 규칙이 그대로 반복될 뿐이라 관리 부담만 늘어난다.
resource "aws_security_group" "data" {
  name        = "${var.name_prefix}-data-sg"
  description = "Allow app-tier access to RDS, ElastiCache, AmazonMQ, EFS"
  vpc_id      = var.vpc_id

  # Egress Rule을 만들지 않는다. SG는 Stateful이라 허용된 Ingress에 대한 응답
  # 트래픽은 그대로 통과하고, 그 외 아웃바운드는 애초에 이 SG가 붙는 자원들이
  # 먼저 시작할 이유가 없다.
  egress = []

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-data-sg"
  })
}

locals {
  # RDS(3306) · ElastiCache(6379) · AmazonMQ AMQPS(5671) · EFS NFS(2049)
  # 넷 다 Private App Subnet 3개 모두에서 들어오는 트래픽을 허용해야 하므로
  # (포트 x CIDR) 조합마다 Ingress Rule을 하나씩 만든다.
  data_sg_ports = {
    mysql = 3306
    redis = 6379
    amqps = 5671
    nfs   = 2049
  }

  data_sg_ingress = {
    for pair in setproduct(keys(local.data_sg_ports), var.private_app_subnet_cidrs) :
    "${pair[0]}-${pair[1]}" => {
      name = pair[0]
      port = local.data_sg_ports[pair[0]]
      cidr = pair[1]
    }
  }
}

resource "aws_vpc_security_group_ingress_rule" "data" {
  for_each = local.data_sg_ingress

  security_group_id = aws_security_group.data.id
  description       = "${upper(each.value.name)} from Private App Subnet ${each.value.cidr}"

  cidr_ipv4   = each.value.cidr
  from_port   = each.value.port
  to_port     = each.value.port
  ip_protocol = "tcp"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-data-sg-${each.key}"
  })
}

# SSM Session Manager로만 접속하는 Bastion용 Security Group
#
# Ingress 규칙이 없다 — 열어둘 포트가 없다. SSM Agent는 아웃바운드로 SSM
# 서비스에 접속을 유지하는 방식이라 인바운드 없이도 세션이 붙는다.
resource "aws_security_group" "bastion" {
  name        = "${var.name_prefix}-bastion-sg"
  description = "SSM-only bastion. No inbound rules."
  vpc_id      = var.vpc_id

  ingress = []

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-bastion-sg"
  })
}

# 패키지 설치(dnf) · SSM · EKS API · kubectl 등 아웃바운드 대상이 다양해
# 목적지를 좁히지 않고 전체 허용한다. 인바운드가 막혀 있어 위험은 아웃바운드
# 목적지가 아니라 인바운드 노출 쪽에 있다.
resource "aws_vpc_security_group_egress_rule" "bastion_all" {
  security_group_id = aws_security_group.bastion.id
  description       = "Allow all outbound"

  cidr_ipv4   = "0.0.0.0/0"
  ip_protocol = "-1"

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-bastion-sg-egress-all"
  })
}
