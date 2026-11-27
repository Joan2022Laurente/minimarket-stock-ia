mock_provider "aws" {
  mock_data "aws_availability_zones" {
    override_during = plan
    defaults        = { names = ["us-east-2a", "us-east-2b", "us-east-2c"] }
  }
}

variables {
  expected_account_id = "000000000000" # Fixture exclusivamente simulado.
}

run "demo_network" {
  command = plan

  variables {
    additional_tags = { Team = "cloud-lab" }
  }

  assert {
    condition     = output.aws_region == "us-east-2" && output.availability_zone == "us-east-2a"
    error_message = "Demo debe usar Ohio y una zona determinista por defecto."
  }

  assert {
    condition = (
      output.vpc_cidr == "10.42.0.0/16" &&
      output.public_subnet_cidr == "10.42.1.0/24" &&
      output.private_subnet_cidr == "10.42.2.0/24"
    )
    error_message = "Los tres bloques de red deben coincidir con el diseño."
  }

  assert {
    condition = tomap(local.project_tags) == tomap({
      Project   = "BuenVecino", Environment = "Demo", Course = "ServiciosCloud",
      ManagedBy = "CloudTeam", Institution = "UTP", Year = "2026", Team = "cloud-lab"
    })
    error_message = "Las etiquetas obligatorias deben coexistir con etiquetas adicionales."
  }
}

run "alternate_zone" {
  command = plan

  variables {
    availability_zone = "us-east-2b"
  }

  assert {
    condition     = output.availability_zone == "us-east-2b"
    error_message = "Demo debe aceptar otra zona válida de Ohio."
  }
}

run "vpc_routing" {
  command = plan

  module {
    source = "../../modules/vpc"
  }

  variables {
    names = {
      vpc                 = "buenvecino-vpc"
      public_subnet       = "buenvecino-public-subnet"
      private_subnet      = "buenvecino-private-subnet"
      internet_gateway    = "buenvecino-igw"
      public_route_table  = "buenvecino-public-rt"
      private_route_table = "buenvecino-private-rt"
    }
    vpc_cidr            = run.demo_network.vpc_cidr
    public_subnet_cidr  = run.demo_network.public_subnet_cidr
    private_subnet_cidr = run.demo_network.private_subnet_cidr
    availability_zone   = run.demo_network.availability_zone
  }

  override_resource {
    target          = aws_vpc.this
    override_during = plan
    values          = { id = "vpc-00000000000000001" }
  }

  override_resource {
    target          = aws_internet_gateway.this
    override_during = plan
    values          = { id = "igw-00000000000000001" }
  }

  override_resource {
    target          = aws_route_table.public
    override_during = plan
    values          = { id = "rtb-00000000000000001" }
  }

  override_resource {
    target          = aws_route_table.private
    override_during = plan
    values          = { id = "rtb-00000000000000002" }
  }

  override_resource {
    target          = aws_subnet.public
    override_during = plan
    values          = { id = "subnet-00000000000000001" }
  }

  override_resource {
    target          = aws_subnet.private
    override_during = plan
    values          = { id = "subnet-00000000000000002" }
  }

  assert {
    condition     = aws_vpc.this.enable_dns_support && aws_vpc.this.enable_dns_hostnames && aws_vpc.this.tags.Name == "buenvecino-vpc"
    error_message = "La VPC personalizada debe habilitar resolución y nombres DNS."
  }

  assert {
    condition = alltrue([
      for subnet in [aws_subnet.public, aws_subnet.private] :
      !subnet.map_public_ip_on_launch && subnet.availability_zone == var.availability_zone && subnet.vpc_id == aws_vpc.this.id
    ])
    error_message = "Ambas subredes deben compartir VPC y AZ y desactivar la IPv4 pública automática."
  }

  assert {
    condition = (
      aws_internet_gateway.this.vpc_id == aws_vpc.this.id &&
      aws_internet_gateway.this.tags.Name == "buenvecino-igw" &&
      aws_route.public_internet.destination_cidr_block == "0.0.0.0/0" &&
      aws_route.public_internet.gateway_id == aws_internet_gateway.this.id &&
      aws_route.public_internet.route_table_id == aws_route_table.public.id &&
      length(aws_route_table.private.route) == 0
    )
    error_message = "Solo la tabla pública debe tener una ruta a Internet por el IGW de la VPC."
  }

  assert {
    condition = (
      aws_route_table_association.public.subnet_id == aws_subnet.public.id &&
      aws_route_table_association.public.route_table_id == aws_route_table.public.id &&
      aws_route_table_association.private.subnet_id == aws_subnet.private.id &&
      aws_route_table_association.private.route_table_id == aws_route_table.private.id
    )
    error_message = "Cada subred debe asociarse explícitamente a su propia tabla."
  }
}

run "security_contract" {
  command = plan

  module {
    source = "../../modules/security"
  }

  variables {
    vpc_id = run.vpc_routing.vpc_id
    name   = "buenvecino-ec2-sg"
  }

  override_resource {
    target          = aws_security_group.ec2
    override_during = plan
    values          = { id = "sg-00000000000000001", ingress = [], egress = [] }
  }

  assert {
    condition = (
      aws_security_group.ec2.name == "buenvecino-ec2-sg" &&
      aws_security_group.ec2.vpc_id == var.vpc_id &&
      length(aws_security_group.ec2.ingress) == 0 &&
      length(aws_security_group.ec2.egress) == 0
    )
    error_message = "El SG personalizado debe carecer de ingress y egress inline."
  }

  assert {
    condition = (
      toset([for rule in aws_vpc_security_group_egress_rule.outbound : rule.from_port]) == toset([443, 5432]) &&
      length(aws_vpc_security_group_egress_rule.outbound) == 2 &&
      alltrue([
        for rule in aws_vpc_security_group_egress_rule.outbound :
        rule.security_group_id == aws_security_group.ec2.id && rule.cidr_ipv4 == "0.0.0.0/0" &&
        rule.ip_protocol == "tcp" && rule.to_port == rule.from_port
      ])
    )
    error_message = "El SG solo debe declarar salida TCP/443 y TCP/5432 por IPv4."
  }
}

run "wrong_region" {
  command = plan

  variables {
    aws_region = "us-east-1"
  }

  expect_failures = [var.aws_region]
}

run "bad_account_format" {
  command = plan

  variables {
    expected_account_id = "invalid"
  }

  expect_failures = [var.expected_account_id]
}

run "wrong_az_region" {
  command = plan

  variables {
    availability_zone = "us-east-1a"
  }

  expect_failures = [var.availability_zone]
}

run "unavailable_az" {
  command = plan

  variables {
    availability_zone = "us-east-2z"
  }

  expect_failures = [var.availability_zone]
}

run "bad_vpc_cidr" {
  command = plan

  variables {
    vpc_cidr = "invalid"
  }

  expect_failures = [var.vpc_cidr]
}

run "noncanonical_public_cidr" {
  command = plan

  variables {
    public_subnet_cidr = "10.42.1.10/24"
  }

  expect_failures = [var.public_subnet_cidr]
}

run "invalid_private_prefix" {
  command = plan

  variables {
    private_subnet_cidr = "10.42.2.0/30"
  }

  expect_failures = [var.private_subnet_cidr]
}

run "public_outside_vpc" {
  command = plan

  variables {
    public_subnet_cidr = "10.43.1.0/24"
  }

  expect_failures = [var.public_subnet_cidr]
}

run "private_outside_vpc" {
  command = plan

  variables {
    private_subnet_cidr = "10.43.2.0/24"
  }

  expect_failures = [var.private_subnet_cidr]
}

run "subnet_overlap" {
  command = plan

  variables {
    private_subnet_cidr = "10.42.1.128/25"
  }

  expect_failures = [var.private_subnet_cidr]
}

run "reserved_tag" {
  command = plan

  variables {
    additional_tags = { project = "wrong" }
  }

  expect_failures = [var.additional_tags]
}
