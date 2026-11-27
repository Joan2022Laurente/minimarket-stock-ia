variable "vpc_id" {
  description = "ID de la VPC personalizada que aloja el grupo de seguridad."
  type        = string
  nullable    = false
}

variable "name" {
  description = "Nombre del grupo de seguridad EC2."
  type        = string
  nullable    = false
}
