output "security_group_id" {
  description = "ID del grupo de seguridad EC2 para Demo."
  value       = aws_security_group.ec2.id
}
