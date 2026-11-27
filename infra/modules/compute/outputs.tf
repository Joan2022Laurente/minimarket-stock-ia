output "instance_id" {
  description = "Identificador EC2 para operaciones por SSM."
  value       = aws_instance.demo.id
}

output "public_ipv4" {
  description = "IPv4 pública asignada por AWS, renovable tras detener e iniciar."
  value       = aws_instance.demo.public_ip
}

output "ami_id" {
  description = "Identificador de la AMI Canonical verificada."
  value       = aws_instance.demo.ami
}

output "root_volume_id" {
  description = "Identificador EBS del dispositivo raíz."
  value       = one(aws_instance.demo.root_block_device).volume_id
}
