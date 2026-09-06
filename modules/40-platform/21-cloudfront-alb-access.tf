data "aws_ec2_managed_prefix_list" "cloudfront" {
  count = var.enable_cloudfront && var.manage_alb_ingress ? 1 : 0

  name = "com.amazonaws.global.cloudfront.origin-facing"
}

resource "aws_vpc_security_group_ingress_rule" "alb_from_cloudfront" {
  count = var.enable_cloudfront && var.manage_alb_ingress ? 1 : 0

  security_group_id = var.alb_security_group_id
  prefix_list_id    = data.aws_ec2_managed_prefix_list.cloudfront[0].id

  description = "HTTP from CloudFront origin-facing prefix list"
  ip_protocol = "tcp"
  from_port   = 80
  to_port     = 80

  tags = merge(var.common_tags, {
    Name = "${var.name_prefix}-alb-from-cloudfront"
  })

  lifecycle {
    precondition {
      condition = contains(
        data.aws_lb.this[0].security_groups,
        var.alb_security_group_id
      )
      error_message = "alb_security_group_id는 지정한 ALB에 실제 연결된 Security Group이어야 한다."
    }
  }
}
