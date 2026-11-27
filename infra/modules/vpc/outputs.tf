output "vpc_id" {
  description = "ID de la VPC personalizada."
  value       = aws_vpc.this.id
}

output "vpc_cidr" {
  description = "CIDR IPv4 de la VPC."
  value       = aws_vpc.this.cidr_block
}

output "public_subnet_id" {
  description = "ID de la subred pública."
  value       = aws_subnet.public.id
}

output "private_subnet_id" {
  description = "ID de la subred privada."
  value       = aws_subnet.private.id
}

output "public_subnet_cidr" {
  description = "CIDR IPv4 de la subred pública."
  value       = aws_subnet.public.cidr_block
}

output "private_subnet_cidr" {
  description = "CIDR IPv4 de la subred privada."
  value       = aws_subnet.private.cidr_block
}

output "availability_zone" {
  description = "Zona de disponibilidad de ambas subredes."
  value       = var.availability_zone
}

output "internet_gateway_id" {
  description = "ID del Internet Gateway."
  value       = aws_internet_gateway.this.id
}

output "public_route_table_id" {
  description = "ID de la tabla de rutas pública."
  value       = aws_route_table.public.id
}

output "private_route_table_id" {
  description = "ID de la tabla de rutas privada."
  value       = aws_route_table.private.id
}
