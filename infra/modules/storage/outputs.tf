output "objects_bucket_name" {
  description = "Nombre del bucket privado para imágenes y comprobantes."
  value       = aws_s3_bucket.data["objects"].bucket
}

output "objects_bucket_arn" {
  description = "ARN del bucket privado de objetos."
  value       = aws_s3_bucket.data["objects"].arn
}

output "backups_bucket_name" {
  description = "Nombre del bucket privado para respaldos diarios y semanales."
  value       = aws_s3_bucket.data["backups"].bucket
}

output "backups_bucket_arn" {
  description = "ARN del bucket privado de respaldos."
  value       = aws_s3_bucket.data["backups"].arn
}
