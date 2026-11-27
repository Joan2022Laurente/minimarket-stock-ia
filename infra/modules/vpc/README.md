# Módulo VPC

Crea una VPC IPv4 personalizada con DNS habilitado y dos subredes en la AZ recibida. La asignación automática de IPv4 pública queda desactivada en ambas. La tabla pública dirige `0.0.0.0/0` al IGW. La privada conserva la ruta local implícita de AWS. Las dos asociaciones son explícitas.

El root Demo valida los CIDR, su pertenencia y disyunción, y la disponibilidad de la AZ en la cuenta. El proveedor raíz aporta las etiquetas comunes y el módulo declara `Name` por recurso compatible. Los outputs identifican la VPC, subredes, AZ, gateway y tablas. [Root Demo](../../environments/demo/README.md)
