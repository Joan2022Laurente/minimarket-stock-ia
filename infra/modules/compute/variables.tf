variable "ami_id" {
  description = "AMI pública de Ubuntu 24.04 AMD64 fijada tras verificar su propietario."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^ami-[a-f0-9]{17}$", var.ami_id))
    error_message = "Indique un ID válido de AMI."
  }
}

variable "subnet_id" {
  description = "Subred pública existente de Demo."
  type        = string
  nullable    = false
}

variable "security_group_id" {
  description = "Grupo de seguridad existente de la EC2."
  type        = string
  nullable    = false
}

variable "instance_profile_name" {
  description = "Perfil IAM de instancia existente."
  type        = string
  nullable    = false
}

variable "tags" {
  description = "Etiquetas del proyecto."
  type        = map(string)
  nullable    = false
}
