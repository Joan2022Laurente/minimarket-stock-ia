# CLOUD-003A/B — Validaciones sanitizadas

## Estación y custodia

| Control | Resultado |
|---|---|
| Estación | Windows `JENNIFER`. Raíz descubierta con `git rev-parse --show-toplevel`. Rama `infra/aws-demo`, base `6dd692d`. Los tres documentos de cierre de CLOUD-002 ya estaban en el commit. Árbol inicial limpio. |
| Herramientas | Terraform `1.17.2` localizado mediante WinGet. AWS CLI `2.42.4` localizado en la instalación de AWS CLI v2. El directorio del CLI quedó en el `PATH` de la sesión de verificación. `buenvecino-tf` figura en los perfiles locales. |
| Estado activo | Workspace por defecto, lineage válido, serial `13`, 12 instancias administradas. Sin archivo de bloqueo residual. SHA-256 `bdedcaf881f85e04e2318b37a63dbbe6d086017a20b476653a383122461b7050`, igual al de CLOUD-002C. Git excluye el estado. |
| Respaldo y ubicación | El estado activo permanece bajo una raíz configurada de OneDrive. Se verificó un respaldo privado fuera de OneDrive y Git, con hash idéntico y ACL de acceso restringida al custodio. Cifrado del volumen sin verificar. |
| MFA | AWS Builder ID pendiente de confirmación humana. |

## Validación local de CLOUD-003A

Se validó una copia aislada de HCL, módulos, pruebas y lockfile. La copia operó con un backend local vacío y rutas de configuración y credenciales AWS sin archivos. Se reutilizó el proveedor `6.74.0` del espejo local con el lockfile en modo de solo lectura. El primer diagnóstico con `init -backend=false` permitió validar pero `providers` requirió inicializar el backend. Se inicializó únicamente el backend vacío del entorno aislado.

| Control | Cobertura |
|---|---|
| `terraform fmt -recursive` y `fmt -check -recursive` | PASS. El chequeo final se repitió sobre la copia aislada de la configuración. |
| `terraform init -input=false -lockfile=readonly`, `validate` y `providers` | PASS. Backend aislado, configuración válida y proveedor fijado. |
| `terraform test` | **20 aprobadas, 0 fallidas.** Son 15 pruebas de red y 5 de IAM/S3. La suite verifica confianza EC2, perfil y asociaciones, políticas exactas, rechazo del bucket compartido, nombres y etiquetas, controles de S3, compatibilidad de red y ventana no vigente optativa. |
| Protección estática | Se verificó `prevent_destroy = true` y `force_destroy = false` en el recurso de ambos buckets. La segunda propiedad también está cubierta por el plan simulado. |
| Preflight DevOps | 11 pruebas aprobadas. La plantilla versionada devolvió `3` por infraestructura y campos de ejemplo pendientes. Cero `FAIL`. Las comprobaciones reales de IMDS/TLS permanecen pendientes. El contrato privado se excluye de Git y se preservó. |

### Inventario esperado de altas IAM y S3

| Módulo | Recurso Terraform | Instancias |
|---|---|---:|
| `iam` | `aws_iam_role.ec2` | 1 |
| `iam` | `aws_iam_instance_profile.ec2` | 1 |
| `iam` | `aws_iam_policy.s3`, Objects y Backups | 2 |
| `iam` | `aws_iam_role_policy_attachment.s3`, Objects y Backups | 2 |
| `iam` | `aws_iam_role_policy_attachment.ssm` | 1 |
| `storage` | `aws_s3_bucket.data`, Objects y Backups | 2 |
| `storage` | `aws_s3_bucket_public_access_block.data` | 2 |
| `storage` | `aws_s3_bucket_ownership_controls.data` | 2 |
| `storage` | `aws_s3_bucket_versioning.data` | 2 |
| `storage` | `aws_s3_bucket_server_side_encryption_configuration.data` | 2 |
| `storage` | `aws_s3_bucket_policy.deny_insecure_transport` | 2 |
| `storage` | `aws_s3_bucket_lifecycle_configuration.data` | 2 |
| | **Total IAM/S3** | **21** |

El plan integrado simulado parte de un estado vacío y devolvió **33 altas, 0 cambios y 0 destrucciones**. Son 21 altas IAM/S3 cotejadas en memoria y 12 instancias de red simuladas. Los módulos VPC y Security, sus pruebas y la configuración de proveedor y backend se preservaron. El comportamiento efectivo de IAM/S3, colisiones globales y convergencia de las 12 direcciones contra AWS corresponden a verificaciones posteriores.

## CLOUD-003B y autorización

**BLOCKED.** El estado activo sigue bajo OneDrive y el traslado necesita autorización específica. Se preservaron el estado activo y su respaldo. En esta fase no se inició el plan real, no se consultaron colisiones remotas y no se generaron el plan binario ni los conteos reales de altas, cambios y destrucciones. CLOUD-003C queda en **NO-GO** hasta resolver custodia, confirmar MFA, realizar y revisar el plan real y obtener autorización independiente. [Procedimiento de custodia](../../CLOUD-003-identidad-almacenamiento.md#custodia-y-plan-real-de-cloud-003b)
