locals {
  project_tags = merge(var.additional_tags, {
    Project     = "BuenVecino"
    Environment = var.environment
    Course      = "ServiciosCloud"
    ManagedBy   = "CloudTeam"
    Institution = "UTP"
    Year        = "2026"
  })

  s3_bucket_suffix = var.s3_bucket_suffix == null ? nonsensitive(substr(sha256("buenvecino/demo/${var.aws_region}/${var.expected_account_id}"), 0, 16)) : var.s3_bucket_suffix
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

module "storage" {
  source = "../../modules/storage"

  bucket_suffix              = local.s3_bucket_suffix
  noncurrent_expiration_days = var.s3_noncurrent_expiration_days
  tags                       = local.project_tags
}

module "iam" {
  source = "../../modules/iam"

  bucket_arns = {
    objects = module.storage.objects_bucket_arn
    backups = module.storage.backups_bucket_arn
  }
  tags = local.project_tags
}

module "compute" {
  source = "../../modules/compute"

  ami_id                = var.compute_ami_id
  subnet_id             = module.vpc.public_subnet_id
  security_group_id     = module.security.security_group_id
  instance_profile_name = module.iam.ec2_instance_profile_name
  tags                  = local.project_tags
}
