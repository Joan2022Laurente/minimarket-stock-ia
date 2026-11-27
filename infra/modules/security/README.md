# Módulo de seguridad

Recibe el nombre y el ID de la VPC personalizada y exporta el ID del SG para la futura EC2. El SG carece de ingress y usa reglas independientes para salida IPv4 TCP/443 y TCP/5432. El proveedor raíz aporta las etiquetas comunes y cada recurso agrega `Name`.

La creación del SG revoca el allow-all de salida inicial de AWS. Las reglas externas agregadas manualmente pueden quedar fuera del estado de Terraform. Tras un aprovisionamiento autorizado, contrastar el conjunto completo del SG con AWS y verificar los SG efectivos de la ENI. [Política de red](../../aws/security-groups.md)
