# Terraform Demo — El Buen Vecino

Root de CLOUD-002. Gestiona la red dedicada y el SG de Demo en Ohio con los módulos `vpc` y `security`. Los módulos `compute` y `storage` y el entorno `prod` son reservas.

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

Los outputs de `outputs.tf` exponen ID y CIDR de VPC y subredes, AZ, IGW, tablas de rutas, SG y región. Tras un aprovisionamiento autorizado, emplearlos para completar el contrato privado de preflight. [Contrato AWS](../../aws/README.md)

## Estado local

El backend usa `infra/environments/demo/terraform.tfstate` en el workspace por defecto. El operador designado de Cloud custodia el directorio con permisos de acceso restringidos y conserva copias privadas, cifradas y versionadas del estado y su backup ante un cambio autorizado. Los demás integrantes revisan mediante las evidencias sanitizadas. Coordinar una ventana con un único operador por vez, usar siempre el bloqueo local y detenerse si aparece un lock o estado inesperado. El bloqueo local cubre el mismo fichero y equipo. Mantener una sola copia operativa, fuera de carpetas sincronizadas, para evitar estados divergentes.

Usar `terraform.tfvars` privado o `TF_VAR_expected_account_id` en la sesión. El binario y cualquier representación JSON del plan son privados porque pueden contener valores de configuración. Guardar el binario con nombre `*.tfplan` en el directorio ignorado `.terraform/`, con acceso concedido solo a los operadores autorizados. No publicar planes ni estados completos.

## Validación reproducible

Desde la raíz del repositorio:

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

1. Confirmar la cuenta en el menú de la consola de Index Zero y cargar el número por el canal privado. Verificar que coincida con STS para `buenvecino-tf`. El proveedor también verifica `allowed_account_ids`.
2. Verificar el workspace `default`, inspeccionar estado local y buscar colisiones por `tag:Project`, nombres y CIDR en Ohio. Revisar cualquier recurso preexistente con el operador.
3. Ejecutar el plan sin aceptar entradas interactivas. Interpretar el código 2 de `-detailed-exitcode` como cambios planificados y el 1 como error.
4. Revisar el plan estructurado de forma local y divulgar solo un resumen. El primer plan debe tener exclusivamente 12 altas de red y reglas. Una diferencia de inventario, modificación o destrucción exige revisión.

```powershell
terraform -chdir=infra/environments/demo plan -input=false -detailed-exitcode -out=.terraform/cloud-002.tfplan
$plan = terraform -chdir=infra/environments/demo show -json .terraform/cloud-002.tfplan | ConvertFrom-Json
$plan.resource_changes | Where-Object mode -eq managed |
  Group-Object -Property { $_.change.actions -join "+" }, type |
  Select-Object Name, Count
Remove-Variable plan
```

La aprobación del plan y el aprovisionamiento de CLOUD-002C son controles humanos separados. [Evidencias y procedimiento](../../../docs/cloud/CLOUD-002-infraestructura-redes.md)
