output "ec2_role_name" {
  description = "Nombre del rol de la futura EC2."
  value       = aws_iam_role.ec2.name
}

output "ec2_role_arn" {
  description = "ARN del rol de la futura EC2."
  value       = aws_iam_role.ec2.arn
}

output "ec2_instance_profile_name" {
  description = "Nombre del perfil de instancia para la futura EC2."
  value       = aws_iam_instance_profile.ec2.name
}

output "ec2_instance_profile_arn" {
  description = "ARN del perfil de instancia para el contrato privado DevOps."
  value       = aws_iam_instance_profile.ec2.arn
}
