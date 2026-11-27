variable "bucket_suffix" {
  description = "Sufijo estable de los dos buckets. Cambiarlo tras el alta implica reemplazo."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^[a-z0-9]{8,24}$", var.bucket_suffix))
    error_message = "Use de 8 a 24 caracteres ASCII en minúscula o dígitos para el sufijo."
  }
}

variable "noncurrent_expiration_days" {
  description = "Días hasta la eliminación de versiones no vigentes. Null conserva las versiones."
  type        = number
  default     = null

  validation {
    condition = var.noncurrent_expiration_days == null ? true : (
      var.noncurrent_expiration_days >= 30 && floor(var.noncurrent_expiration_days) == var.noncurrent_expiration_days
    )
    error_message = "Use null o un número entero de al menos 30 días para versiones no vigentes."
  }
}

variable "tags" {
  description = "Etiquetas del proyecto para los buckets."
  type        = map(string)
  nullable    = false
}
