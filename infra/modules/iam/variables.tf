variable "bucket_arns" {
  description = "ARN de cada bucket privado, sin prefijos de objetos ni comodines."
  type = object({
    objects = string
    backups = string
  })
  nullable = false

  validation {
    condition = (
      var.bucket_arns.objects != var.bucket_arns.backups &&
      alltrue([for arn in [var.bucket_arns.objects, var.bucket_arns.backups] : can(regex("^arn:aws:s3:::[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$", arn))])
    )
    error_message = "Indique dos ARN de buckets S3 distintos, sin rutas ni comodines."
  }
}

variable "tags" {
  description = "Etiquetas del proyecto para IAM."
  type        = map(string)
  nullable    = false
}
