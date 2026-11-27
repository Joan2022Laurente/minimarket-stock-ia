# CLOUD-001 — Preparación de la cuenta y estación

| Control | Estado de partida |
|---|---|
| Cuenta | Index Zero. Obtener el ID de la consola independientemente de STS antes del plan real. |
| Sesión | `buenvecino` inicia sesión. `buenvecino-tf` usa credenciales temporales mediante `credential_process`. Si expira, el operador renueva con `aws login --profile buenvecino`. |
| Regiones | AWS Demo en Ohio (`us-east-2`). Supabase en Virginia (`us-east-1`). |
| Presupuesto existente | USD 10 por mes, con consumo real al 50 %, pronóstico al 80 % y consumo real al 100 %, según verificación anterior reportada por el operador. |
| Free Plan y créditos | Activo en la última comprobación reportada. Saldo histórico confirmado de USD 120, sin comprobación de saldo en CLOUD-002. |
| MFA de Builder ID | Pendiente de confirmación humana. |
| GitHub | El push anterior devolvió HTTP 403. El trabajo local y la planificación pueden continuar. |

Usar el perfil temporal para las lecturas AWS en Ohio y conservar la VPC predeterminada. Las SCP y permisos efectivos delimitan las consultas disponibles. Escalar cualquier rechazo con la operación fallida y su código. [Restricciones de SCP](https://docs.aws.amazon.com/organizations/latest/userguide/orgs_manage_policies_scps.html)

El handoff de INIT-001 aporta los contratos de la aplicación y sus gates. La migración 004, el alta de usuarios, la verificación PostgreSQL `verify-full`, la revisión de PBKDF2 y vulnerabilidades residuales, y el ensayo de AWS/S3/GHCR/HTTPS/rendimiento siguen pendientes para exposición pública. [Handoff INIT-001](../devops/INIT-001-handoff-produccion.md) · [CLOUD-002](CLOUD-002-infraestructura-redes.md)
