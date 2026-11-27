# CLOUD-001 — Preparación de la cuenta y estación

| Control | Estado de partida |
|---|---|
| Cuenta | Index Zero. En el cierre de CLOUD-002C, `expected_account_id`, el propietario del estado y STS coincidieron. Conservar el identificador completo en las entradas privadas. |
| Sesión | `buenvecino` inicia sesión. `buenvecino-tf` usa credenciales temporales mediante `credential_process`. Si expira, el operador renueva con `aws login --profile buenvecino`. |
| Regiones | AWS Demo en Ohio (`us-east-2`). Supabase en Virginia (`us-east-1`). |
| Presupuesto existente | USD 10 por mes, con consumo real al 50 %, pronóstico al 80 % y consumo real al 100 %, según verificación anterior reportada por el operador. |
| Free Plan y créditos | Activo en la última comprobación reportada. Saldo histórico confirmado de USD 120, sin comprobación de saldo en CLOUD-002. |
| MFA de AWS Builder ID | El operador confirmó que está sin configurar. Autorizó una excepción interna temporal limitada a CLOUD-003. Registrar y revisar el riesgo residual antes del despliegue público. El MFA de Builder ID se verifica por separado del usuario root de AWS. |
| GitHub | El push anterior devolvió HTTP 403. El trabajo local y la planificación pueden continuar. |

Usar el perfil temporal para las lecturas AWS en Ohio y conservar la VPC predeterminada. Las SCP y permisos efectivos delimitan las consultas disponibles. Escalar cualquier rechazo con la operación fallida y su código. [Restricciones de SCP](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_policies_scps.html)

## Estación de administración de Demo

El operador confirmó la transferencia desde la estación Windows `USER` a la estación Windows `JENNIFER`. El responsable actual asumió la custodia del estado local y del respaldo privado. `JENNIFER` es la estación de administración autorizada. Reservar una sola ventana con un único operador y mantener habilitado el bloqueo de Terraform. Cualquier copia anterior queda retirada de la operación por política de custodia. El equipo anterior queda fuera del alcance de esta verificación. La estación actual utiliza la sesión temporal de su propio perfil.

Desde el checkout, resolver las rutas de la sesión en Windows. Si una herramienta está instalada pero falta en `PATH`, localizarla con el gestor que la instaló y agregar su directorio a la sesión. El `credential_process` de `buenvecino-tf` requiere que `aws` se pueda resolver en el `PATH` heredado por Terraform.

```powershell
$repo = git rev-parse --show-toplevel
Set-Location -LiteralPath $repo
[Environment]::UserName
git branch --show-current
git rev-parse --short HEAD
Get-Command aws, terraform | Select-Object Name, Source
aws --version
terraform version
aws configure list-profiles
```

En CLOUD-003B el operador confirmó que el checkout actual de `JENNIFER` es la única copia operativa autorizada. El componente histórico `OneDrive` de la ruta no corresponde a sincronización activa. La comprobación local no encontró un proceso OneDrive en ejecución ni una raíz registrada que coincidiera con el checkout. Se mantiene el backend local en su ubicación original y el respaldo privado separado. [Custodia y recuperación de CLOUD-002](CLOUD-002-infraestructura-redes.md#custodia-y-recuperación)

El handoff de INIT-001 aporta los contratos de la aplicación y sus gates. La migración 004, el alta de usuarios, la verificación PostgreSQL `verify-full`, la revisión de PBKDF2 y vulnerabilidades residuales, y el ensayo de AWS/S3/GHCR/HTTPS/rendimiento siguen pendientes para exposición pública. [Handoff INIT-001](../devops/INIT-001-handoff-produccion.md) · [CLOUD-002](CLOUD-002-infraestructura-redes.md)
