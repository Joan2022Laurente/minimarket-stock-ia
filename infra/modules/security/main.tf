resource "aws_security_group" "ec2" {
  name        = var.name
  description = "Buen Vecino Demo EC2 - no ingress, HTTPS and PostgreSQL egress"
  vpc_id      = var.vpc_id
  tags        = { Name = var.name }
}

locals {
  egress = {
    https    = { port = 443, description = "HTTPS for SSM, AWS APIs, S3 and GHCR" }
    supabase = { port = 5432, description = "Supabase PostgreSQL Session Pooler" }
  }
}

resource "aws_vpc_security_group_egress_rule" "outbound" {
  for_each = local.egress

  security_group_id = aws_security_group.ec2.id
  description       = each.value.description
  ip_protocol       = "tcp"
  from_port         = each.value.port
  to_port           = each.value.port
  cidr_ipv4         = "0.0.0.0/0"
  tags              = { Name = "${var.name}-egress-${each.key}" }
}
