variable "names" {
  description = "Nombres de los recursos de red etiquetables."
  type = object({
    vpc                 = string
    public_subnet       = string
    private_subnet      = string
    internet_gateway    = string
    public_route_table  = string
    private_route_table = string
  })
  nullable = false
}

variable "vpc_cidr" {
  description = "CIDR IPv4 canónico de la VPC."
  type        = string
  nullable    = false
}

variable "public_subnet_cidr" {
  description = "CIDR IPv4 canónico de la subred pública."
  type        = string
  nullable    = false
}

variable "private_subnet_cidr" {
  description = "CIDR IPv4 canónico de la subred privada."
  type        = string
  nullable    = false
}

variable "availability_zone" {
  description = "Zona estándar disponible para ambas subredes."
  type        = string
  nullable    = false
}
