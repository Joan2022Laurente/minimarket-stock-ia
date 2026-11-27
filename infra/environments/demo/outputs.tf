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
