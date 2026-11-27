locals {
  project_tags = merge(var.additional_tags, {
    Project     = "BuenVecino"
    Environment = var.environment
    Course      = "ServiciosCloud"
    ManagedBy   = "CloudTeam"
    Institution = "UTP"
    Year        = "2026"
  })
}

module "vpc" {
  source = "../../modules/vpc"

  names               = var.names
  vpc_cidr            = var.vpc_cidr
  public_subnet_cidr  = var.public_subnet_cidr
  private_subnet_cidr = var.private_subnet_cidr
  availability_zone   = var.availability_zone
}

module "security" {
  source = "../../modules/security"

  vpc_id = module.vpc.vpc_id
  name   = var.names.security_group
}
