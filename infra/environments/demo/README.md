# Terraform Demo — El Buen Vecino

Root de Demo en Ohio. CLOUD-002 gestiona la red dedicada y el SG con los módulos `vpc` y `security`. CLOUD-003A incorpora IAM y S3 para la futura EC2. El módulo `compute` y el entorno `prod` siguen como reservas. [CLOUD-003](../../../docs/cloud/CLOUD-003-identidad-almacenamiento.md)

## Versiones y entradas

Terraform `>= 1.11, < 2.0` permite validaciones cruzadas de variables y overrides durante la fase de plan del proveedor simulado. AWS Provider `~> 6.74.0` limita cambios automáticos a parches de la versión menor seleccionada. `terraform init` generó el lockfile con AWS `6.74.0` firmado por HashiCorp. Revisar y volver a validar cualquier actualización del pin. [Release de AWS Provider](https://github.com/hashicorp/terraform-provider-aws/releases/tag/v6.74.0) · [Terraform 1.11](https://www.hashicorp.com/es/blog/terraform-1-11-ephemeral-values-managed-resources-write-only-arguments)

| Entrada | Valor inicial |
|---|---|
| `aws_region`, `aws_profile`, `environment` | `us-east-2`, `buenvecino-tf`, `Demo`. |
| `expected_account_id` | Sin default. ID confirmado por el operador en la consola de Index Zero. Guardar solo en una entrada privada. |
| `availability_zone` | `us-east-2a`. El proveedor consulta las AZ estándar disponibles con `DescribeAvailabilityZones`. |
| `vpc_cidr`, `public_subnet_cidr`, `private_subnet_cidr` | `10.42.0.0/16`, `10.42.1.0/24`, `10.42.2.0/24`. IPv4 canónicos. |
| `names` | Objeto con los nombres `buenvecino-*` definidos en `variables.tf`. |
| `additional_tags` | Mapa opcional. `Name` y las seis etiquetas del proyecto están reservadas. |
| `s3_bucket_suffix` | `null` usa el sufijo determinista. El alternativo privado se reserva para colisiones antes de crear los buckets. |
| `s3_noncurrent_expiration_days` | `null` conserva las versiones. La ventana optativa de 30 días o más requiere validar recuperación y costos. |

Los outputs de `outputs.tf` exponen ID y CIDR de VPC y subredes, AZ, IGW, tablas de rutas, SG y región. Tras un aprovisionamiento autorizado, emplearlos para completar el contrato privado de preflight. [Contrato AWS](../../aws/README.md)

## Estado local

El backend usa `infra/environments/demo/terraform.tfstate` en el workspace por defecto. El operador designado de Cloud custodia el directorio con permisos de acceso restringidos y conserva copias privadas, cifradas y versionadas del estado y su backup ante un cambio autorizado. Los demás integrantes revisan mediante las evidencias sanitizadas. Coordinar una ventana con un único operador por vez, usar siempre el bloqueo local y detenerse si aparece un lock o estado inesperado. El bloqueo local cubre el mismo fichero y equipo. Mantener una sola copia operativa, fuera de carpetas sincronizadas, para evitar estados divergentes.

Usar `terraform.tfvars` privado o `TF_VAR_expected_account_id` en la sesión. El binario y cualquier representación JSON del plan son privados porque pueden contener valores de configuración. Guardar el binario con nombre `*.tfplan` en el directorio ignorado `.terraform/`, con acceso concedido solo a los operadores autorizados. No publicar planes ni estados completos.

## Validación reproducible

Ejecutar los comandos desde la raíz de una copia aislada con la configuración, el lockfile, los módulos y las pruebas en las mismas rutas relativas. Excluir de la copia el estado y los archivos privados de variables:

```powershell
terraform fmt -recursive
terraform fmt -check -recursive
terraform -chdir=infra/environments/demo init -input=false
terraform -chdir=infra/environments/demo validate
terraform -chdir=infra/environments/demo providers
terraform -chdir=infra/environments/demo test
```

La suite declara `mock_provider "aws"` y todos sus casos usan `command = plan`. El ID de fixture existe solo para esas pruebas.

## Plan real de solo lectura

El plan histórico de CLOUD-002B queda invalidado para futuras aplicaciones. El plan real de CLOUD-003B requiere custodia exclusiva fuera de sincronización, cuenta confirmada por STS, inventario y un archivo de plan privado. Debe conservar las 12 direcciones de red e incluir únicamente altas IAM y S3. Cualquier diferencia exige revisión. [Custodia y precondiciones de CLOUD-003B](../../../docs/cloud/CLOUD-003-identidad-almacenamiento.md#custodia-y-plan-real-de-cloud-003b) · [Evidencias CLOUD-002](../../../docs/cloud/CLOUD-002-infraestructura-redes.md)
