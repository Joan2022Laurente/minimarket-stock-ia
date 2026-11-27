variable "aws_region" {
  description = "Región AWS autorizada para Demo."
  type        = string
  default     = "us-east-2"
  nullable    = false

  validation {
    condition     = var.aws_region == "us-east-2"
    error_message = "Demo solo puede operar en us-east-2 (Ohio)."
  }
}

variable "expected_account_id" {
  description = "ID de Index Zero confirmado de forma independiente en la consola por el operador."
  type        = string
  sensitive   = true
  nullable    = false

  validation {
    condition     = can(regex("^[0-9]{12}$", var.expected_account_id))
    error_message = "El ID esperado de AWS debe contener exactamente 12 dígitos."
  }
}

variable "aws_profile" {
  description = "Perfil local autorizado de Terraform con credenciales temporales."
  type        = string
  default     = "buenvecino-tf"
  nullable    = false

  validation {
    condition     = var.aws_profile == "buenvecino-tf"
    error_message = "Utilice el perfil temporal buenvecino-tf."
  }
}

variable "availability_zone" {
  description = "Zona estándar de Ohio disponible en la cuenta para ambas subredes."
  type        = string
  default     = "us-east-2a"
  nullable    = false

  validation {
    condition     = can(regex("^us-east-2[a-z]$", var.availability_zone))
    error_message = "Indique una zona de disponibilidad estándar de Ohio."
  }

  validation {
    condition     = contains(data.aws_availability_zones.available.names, var.availability_zone)
    error_message = "La zona seleccionada debe estar disponible en Ohio para esta cuenta."
  }
}

variable "environment" {
  description = "Valor obligatorio de la etiqueta Environment."
  type        = string
  default     = "Demo"
  nullable    = false

  validation {
    condition     = var.environment == "Demo"
    error_message = "El entorno de este root es Demo."
  }
}

variable "s3_bucket_suffix" {
  description = "Sufijo alternativo privado y estable, solo para resolver colisiones antes de crear los buckets."
  type        = string
  default     = null

  validation {
    condition     = var.s3_bucket_suffix == null ? true : can(regex("^[a-z0-9]{8,24}$", var.s3_bucket_suffix))
    error_message = "Use null o un sufijo de 8 a 24 letras minúsculas ASCII y dígitos."
  }
}

variable "compute_ami_id" {
  description = "AMI Canonical Ubuntu 24.04 AMD64 seleccionada en Ohio. Revisar un plan nuevo antes de actualizarla."
  type        = string
  default     = "ami-09cdee81def788c75"
  nullable    = false
}

variable "s3_noncurrent_expiration_days" {
  description = "Ventana optativa de versiones no vigentes, sujeta a aprobar costos y recuperación."
  type        = number
  default     = null

  validation {
    condition = var.s3_noncurrent_expiration_days == null ? true : (
      var.s3_noncurrent_expiration_days >= 30 && floor(var.s3_noncurrent_expiration_days) == var.s3_noncurrent_expiration_days
    )
    error_message = "Use null o un número entero de al menos 30 días."
  }
}

variable "names" {
  description = "Nombres de los recursos etiquetables, incluidos los nombres del perímetro."
  type = object({
    vpc                 = string
    public_subnet       = string
    private_subnet      = string
    internet_gateway    = string
    public_route_table  = string
    private_route_table = string
    security_group      = string
  })
  default = {
    vpc                 = "buenvecino-vpc"
    public_subnet       = "buenvecino-public-subnet"
    private_subnet      = "buenvecino-private-subnet"
    internet_gateway    = "buenvecino-igw"
    public_route_table  = "buenvecino-public-rt"
    private_route_table = "buenvecino-private-rt"
    security_group      = "buenvecino-ec2-sg"
  }
  nullable = false

  validation {
    condition = alltrue([
      for name in values(var.names) : can(regex("^buenvecino-[a-z0-9][a-z0-9-]{0,62}$", name))
    ]) && length(distinct(values(var.names))) == length(values(var.names))
    error_message = "Use nombres distintos con prefijo buenvecino-, en minúsculas, con cifras o guiones."
  }
}

variable "vpc_cidr" {
  description = "CIDR IPv4 canónico de la VPC, con máscara de /16 a /28."
  type        = string
  default     = "10.42.0.0/16"
  nullable    = false

  validation {
    condition     = try(cidrnetmask(var.vpc_cidr) != "" && cidrhost(var.vpc_cidr, 0) == split("/", var.vpc_cidr)[0] && can(regex("^(1[6-9]|2[0-8])$", split("/", var.vpc_cidr)[1])), false)
    error_message = "vpc_cidr debe ser una red IPv4 canónica con máscara de /16 a /28."
  }
}

variable "public_subnet_cidr" {
  description = "CIDR IPv4 canónico de la subred pública, contenido en vpc_cidr."
  type        = string
  default     = "10.42.1.0/24"
  nullable    = false

  validation {
    condition     = try(cidrnetmask(var.public_subnet_cidr) != "" && cidrhost(var.public_subnet_cidr, 0) == split("/", var.public_subnet_cidr)[0] && can(regex("^(1[6-9]|2[0-8])$", split("/", var.public_subnet_cidr)[1])), false)
    error_message = "public_subnet_cidr debe ser una red IPv4 canónica con máscara de /16 a /28."
  }

  validation {
    condition = try(
      tonumber(split("/", var.public_subnet_cidr)[1]) >= tonumber(split("/", var.vpc_cidr)[1]) &&
      cidrhost("${cidrhost(var.public_subnet_cidr, 0)}/${split("/", var.vpc_cidr)[1]}", 0) == cidrhost(var.vpc_cidr, 0),
      true
    )
    error_message = "La subred pública debe estar completamente dentro de la VPC."
  }
}

variable "private_subnet_cidr" {
  description = "CIDR IPv4 canónico de la subred privada, contenido en vpc_cidr y disjunto de la pública."
  type        = string
  default     = "10.42.2.0/24"
  nullable    = false

  validation {
    condition     = try(cidrnetmask(var.private_subnet_cidr) != "" && cidrhost(var.private_subnet_cidr, 0) == split("/", var.private_subnet_cidr)[0] && can(regex("^(1[6-9]|2[0-8])$", split("/", var.private_subnet_cidr)[1])), false)
    error_message = "private_subnet_cidr debe ser una red IPv4 canónica con máscara de /16 a /28."
  }

  validation {
    condition = try(
      tonumber(split("/", var.private_subnet_cidr)[1]) >= tonumber(split("/", var.vpc_cidr)[1]) &&
      cidrhost("${cidrhost(var.private_subnet_cidr, 0)}/${split("/", var.vpc_cidr)[1]}", 0) == cidrhost(var.vpc_cidr, 0),
      true
    )
    error_message = "La subred privada debe estar completamente dentro de la VPC."
  }

  validation {
    # Canonical CIDRs overlap exactly when either contains the other's network address.
    condition = try(
      cidrhost("${cidrhost(var.public_subnet_cidr, 0)}/${split("/", var.private_subnet_cidr)[1]}", 0) != cidrhost(var.private_subnet_cidr, 0) &&
      cidrhost("${cidrhost(var.private_subnet_cidr, 0)}/${split("/", var.public_subnet_cidr)[1]}", 0) != cidrhost(var.public_subnet_cidr, 0),
      true
    )
    error_message = "Las subredes pública y privada no pueden solaparse."
  }
}

variable "additional_tags" {
  description = "Etiquetas adicionales del proveedor. Name y las seis etiquetas del proyecto están reservadas."
  type        = map(string)
  default     = {}
  nullable    = false

  validation {
    condition = alltrue([
      for key, value in var.additional_tags :
      try(length(trimspace(key)) > 0 && length(key) <= 128 && length(value) <= 256 &&
        !startswith(lower(key), "aws:") &&
      !contains(["name", "project", "environment", "course", "managedby", "institution", "year"], lower(key)), false)
    ])
    error_message = "Las etiquetas adicionales deben respetar los límites de AWS y no usar nombres reservados del proyecto."
  }
}
