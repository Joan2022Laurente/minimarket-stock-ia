# CLOUD-002 — Evidencias sanitizadas

## Estación y revisión inicial

| Control | Resultado observado |
|---|---|
| Git | `2.45.1.windows.1`, rama `infra/aws-demo`, base `0485842`. Árbol limpio al inicio. La base conserva la recuperación `97bf2b0` y la integración INIT-001. `origin/genni` local en `483bed4`. |
| Terraform | `1.17.2`, Windows AMD64. |
| AWS CLI | `2.42.4`, Windows AMD64. |
| AWS Provider | `hashicorp/aws` `6.74.0`, instalado mediante `terraform init` y firma verificada por Terraform. El lockfile retuvo la versión al repetir init en modo readonly. |
| Formato Terraform | PASS. `terraform fmt -recursive` y `terraform fmt -check -recursive` desde la raíz, incluidos ambos módulos. |
| Esquema y dependencias | PASS. `terraform validate` y `terraform providers` en Demo. |
| Terraform test | PASS. 15 aprobadas, 0 fallidas. Todos los casos usaron `mock_provider "aws"` y `command = plan`. |
| Preflight DevOps | PASS. 11 aprobadas con Python local sin red. El contrato de ejemplo devolvió 3, esperado por identificadores y datos operativos pendientes. La validación EC2/IMDS/Supabase real quedó NOT RUN. |
| Git | PASS. `git diff --check` para el cambio local y `git check-ignore` con 17 rutas privadas excluidas y 8 rutas versionables. |

Las advertencias de espacios finales del commit histórico `97bf2b0` se localizaron en `INIT-005-automatizacion-continuidad.md:232`, `INIT-006-integracion-continua.md:165` e `INIT-007-integracion-aws.md:176`.

## Plan simulado

La salida estructurada de `terraform test -json -verbose` del caso `demo_network` contiene las siguientes altas gestionadas. La consulta de zonas es una fuente de datos.

| Tipo gestionado | Instancias |
|---|---:|
| VPC | 1 |
| Subred | 2 |
| Internet Gateway | 1 |
| Tabla de rutas | 2 |
| Asociación de tabla de rutas | 2 |
| Ruta pública | 1 |
| Security Group | 1 |
| Regla de egress | 2 |
| **Total** | **12** |

Conteo simulado `create=12 change=0 destroy=0`. El inventario gestionado se verificó contra las direcciones exactas de estos recursos. Las pruebas comprobaron rutas y asociaciones, DNS, AZ, IPv4 automática, rangos de red, etiquetas y las dos reglas TCP. La revocación del egress predeterminado está documentada por el proveedor. La verificación efectiva en AWS queda para CLOUD-002C. [Proveedor AWS](https://registry.terraform.io/providers/hashicorp/aws/6.74.0/docs/resources/security_group)

## AWS y plan real

| Control | Resultado observado |
|---|---|
| STS | PASS. Sesión temporal de `buenvecino-tf` operativa. Cuenta observada `********8899`. |
| Cuenta esperada | PASS. El ID confirmado por el operador en la consola de Index Zero y configurado en el `terraform.tfvars` ignorado por Git coincidió con STS y con el valor usado en el plan. |
| Región y AZ | PASS. Plan real en `us-east-2`, ambas subredes en `us-east-2a`. |
| Estado | PASS. Workspace `default`, sin estado o lock en el root Demo. |
| Inventario EC2 | PASS. La consulta de CLOUD-002B confirmó una VPC predeterminada. El inventario previo reportó cero coincidencias para el CIDR aprobado de VPC y para los filtros de nombres y etiquetas del proyecto. La VPC predeterminada queda fuera de las direcciones gestionadas por el plan. |
| Formato y esquema | PASS. `terraform fmt -check -recursive` y `terraform validate` ejecutados de nuevo antes del plan. |
| Plan real | PASS. `terraform plan -detailed-exitcode` devolvió 2. `terraform show -json` confirmó **12 altas, 0 cambios y 0 destrucciones**, con las mismas direcciones y acciones del plan simulado. |
| Binario privado | PASS. `infra/environments/demo/.terraform/cloud-002b-private/cloud-002.tfplan`, ignorado por Git y protegido por ACL local del operador. JSON procesado en memoria. |
| Aprovisionamiento | NOT RUN. CLOUD-002C queda pendiente de autorización humana. |

SHA-256 del binario revisado `9d0db05dd6790e66cd9c8715ef59689d994f38831f3a77ff51c2d376ef95d17c`.

La revisión estructurada confirmó los CIDR `10.42.0.0/16`, `10.42.1.0/24` y `10.42.2.0/24`, ambos atributos DNS habilitados, IPv4 pública automática deshabilitada, asociaciones explícitas y una única ruta por IGW desde la tabla pública. El SG carece de reglas de ingreso declaradas y de reglas inline. Declara solo salida TCP/443 y TCP/5432 mediante recursos independientes a `0.0.0.0/0`. Se verificaron las etiquetas obligatorias en los recursos etiquetables. El proveedor difiere el valor efectivo de ingress hasta el aprovisionamiento, por lo que deberá cotejarse en AWS después de que CLOUD-002C se autorice y ejecute.

La decisión al cierre de CLOUD-002B era **GO para revisión humana**. La revisión posterior de CLOUD-002C detectó un cambio de estado que invalida ese plan para aplicar.

## CLOUD-002C — Consolidación y verificación de la red existente

| Control | Resultado observado |
|---|---|
| Git y configuración | PASS. Rama `infra/aws-demo`, base inicial `0485842`. Los 11 archivos `.tf` y el lockfile coincidieron byte a byte con los archivos del plan. Las variables efectivas coincidieron con las del binario. `terraform fmt -check -recursive` y `terraform validate` pasaron. |
| Identidad y alcance | PASS. `buenvecino-tf`, cuenta `********8899` coincidente con la entrada confirmada por el operador. `us-east-2a` disponible en `us-east-2`. |
| Hash y plan | PASS. El SHA-256 histórico coincide. El JSON se inspeccionó en memoria. El inventario y las acciones coinciden con el simulado, con 12 altas y cero modificaciones o destrucciones. |
| Discrepancia de CLOUD-002B | La primera comparación en PowerShell señaló una diferencia. La verificación posterior comparó las direcciones completas y las acciones en Python y confirmó la igualdad. La comprobación de CLOUD-002C volvió a confirmarla. |
| Precondición de estado para aplicar | BLOCKED. El plan guardado partía de un estado vacío. Al comenzar CLOUD-002C, `terraform.tfstate` ya contenía las 12 direcciones gestionadas y el data source de AZ. La última escritura observada al archivo fue el 27/11/2026 a las 12:36 UTC. Ese dato no identifica quién ejecutó la operación, cuándo se inició ni qué commit usó. |
| Aprobación, MFA y apply | NOT RUN. El origen de la red existente y el estado de MFA están pendientes de confirmación del operador. No se ejecutó apply en CLOUD-002C y no existe un commit aplicado atribuible a esta revisión. |
| VPC y subredes | PASS. VPC personalizada disponible con CIDR `10.42.0.0/16`, atributos DNS y etiquetas verificados. Las dos subredes estaban disponibles en `us-east-2a`, con los CIDR previstos e IPv4 pública automática deshabilitada. La VPC predeterminada de la cuenta sigue separada. |
| IGW y rutas | PASS. IGW unido solo a la VPC del proyecto. Ambas tablas tienen asociación explícita y ruta local activa. Solo la pública tiene la ruta activa `0.0.0.0/0` al IGW. |
| SG efectivo | PASS. Cero ingress y exactamente TCP/443 y TCP/5432 de salida a `0.0.0.0/0`, sin reglas IPv6 ni regla de salida para todos los protocolos. |
| Inventario adicional | PASS para el alcance verificado. El estado no incluye EC2, NAT, EIP, S3 ni IAM. Las lecturas de la VPC también descartaron EC2, NAT y asociaciones EIP. El SG predeterminado, la tabla principal y la ACL predeterminada son componentes implícitos de AWS. |
| Estado local | PASS de lectura. Se conservó byte a byte y sin bloqueo residual. Git lo ignora. Su ACL es heredada y la revisión no encontró reglas Allow para Everyone, Users ni Authenticated Users. |
| Convergencia de diagnóstico | PASS. Plan de solo lectura sin guardar un binario nuevo. Código 0, `No changes. Your infrastructure matches the configuration.` |
| Respaldo y contrato DevOps | NOT RUN. Pendientes de conciliar la procedencia y custodia del estado. |
| Costos | USD 0 al mes de costo directo previsto para la red observada. [Precios de Amazon VPC](https://aws.amazon.com/vpc/pricing/) |

**NO-GO para aplicar el binario de CLOUD-002B o iniciar CLOUD-003.** Conservar el estado actual y el binario como evidencia. Confirmar con el operador la procedencia de la red, el custodio y MFA antes de cerrar CLOUD-002C.
