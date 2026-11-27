output "vpc_id" {
  description = "ID de la VPC personalizada."
  value       = module.vpc.vpc_id
}

output "vpc_cidr" {
  description = "CIDR IPv4 de la VPC."
  value       = module.vpc.vpc_cidr
}

output "public_subnet_id" {
  description = "ID de la subred pública."
  value       = module.vpc.public_subnet_id
}

output "private_subnet_id" {
  description = "ID de la subred privada."
  value       = module.vpc.private_subnet_id
}

output "public_subnet_cidr" {
  description = "CIDR IPv4 de la subred pública."
  value       = module.vpc.public_subnet_cidr
}

output "private_subnet_cidr" {
  description = "CIDR IPv4 de la subred privada."
  value       = module.vpc.private_subnet_cidr
}

output "availability_zone" {
  description = "Zona de disponibilidad de ambas subredes."
  value       = module.vpc.availability_zone
}

output "internet_gateway_id" {
  description = "ID del Internet Gateway."
  value       = module.vpc.internet_gateway_id
}

output "public_route_table_id" {
  description = "ID de la tabla de rutas pública."
  value       = module.vpc.public_route_table_id
}

output "private_route_table_id" {
  description = "ID de la tabla de rutas privada."
  value       = module.vpc.private_route_table_id
}

output "security_group_id" {
  description = "ID del grupo de seguridad EC2."
  value       = module.security.security_group_id
}

output "aws_region" {
  description = "Región AWS del entorno Demo."
  value       = var.aws_region
}

output "ec2_role_name" {
  description = "Nombre del rol IAM de la futura EC2."
  value       = module.iam.ec2_role_name
}

output "ec2_role_arn" {
  description = "ARN del rol IAM de la futura EC2."
  value       = module.iam.ec2_role_arn
}

output "ec2_instance_profile_name" {
  description = "Nombre del perfil IAM de la futura EC2."
  value       = module.iam.ec2_instance_profile_name
}

output "ec2_instance_profile_arn" {
  description = "ARN del perfil IAM para el contrato DevOps posterior."
  value       = module.iam.ec2_instance_profile_arn
}

output "objects_bucket_name" {
  description = "Nombre del bucket de imágenes y comprobantes del backend."
  value       = module.storage.objects_bucket_name
}

output "objects_bucket_arn" {
  description = "ARN del bucket de objetos Demo."
  value       = module.storage.objects_bucket_arn
}

output "backups_bucket_name" {
  description = "Nombre del bucket de respaldos del host."
  value       = module.storage.backups_bucket_name
}

output "backups_bucket_arn" {
  description = "ARN del bucket de respaldos Demo."
  value       = module.storage.backups_bucket_arn
}

output "ec2_instance_id" {
  description = "Identificador EC2 de Demo."
  value       = module.compute.instance_id
}

output "ec2_public_ipv4" {
  description = "IPv4 pública dinámica de la instancia."
  value       = module.compute.public_ipv4
}

output "ec2_ami_id" {
  description = "AMI Ubuntu seleccionada."
  value       = module.compute.ami_id
}

output "ec2_root_volume_id" {
  description = "EBS raíz de la instancia."
  value       = module.compute.root_volume_id
}
