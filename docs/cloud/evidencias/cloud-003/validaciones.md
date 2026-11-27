# CLOUD-003A/B — Validaciones sanitizadas

## Estación y custodia

| Control | Resultado |
|---|---|
| Estación | Windows `JENNIFER`. Raíz descubierta con `git rev-parse --show-toplevel`. Rama `infra/aws-demo`, base `6dd692d`. Los tres documentos de cierre de CLOUD-002 ya estaban en el commit. Árbol inicial limpio. |
| Herramientas | Terraform `1.17.2` localizado mediante WinGet. AWS CLI `2.42.4` localizado en la instalación de AWS CLI v2. El directorio del CLI quedó en el `PATH` de la sesión de verificación. `buenvecino-tf` figura en los perfiles locales. |
| Estado activo | Workspace por defecto, lineage válido, serial `13`, 12 instancias administradas. Sin archivo de bloqueo residual. SHA-256 `bdedcaf881f85e04e2318b37a63dbbe6d086017a20b476653a383122461b7050`, igual al de CLOUD-002C. Git excluye el estado. |
| Respaldo y ubicación | La ruta del estado coincidía con el valor de la variable local de OneDrive en la verificación inicial. La sincronización activa se revisó en CLOUD-003B. Se verificó un respaldo privado fuera de OneDrive y Git, con hash idéntico y ACL restringida al custodio. Cifrado del volumen sin verificar. |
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

## Bloqueo inicial de CLOUD-003B

La revisión inicial bloqueó el plan por la ubicación. El operador aclaró posteriormente que la ruta histórica de OneDrive no corresponde a sincronización activa y autorizó el checkout visible como única copia operativa. Esta aclaración resuelve el bloqueo inicial y sustituye la propuesta de traslado.

## CLOUD-003B — Plan real

| Control | Resultado |
|---|---|
| Estación y base | Windows `JENNIFER`, rama `infra/aws-demo`, base `12e5f9e`. El HCL coincide con el commit validado `fbdc7f4`. Árbol limpio al iniciar. |
| Custodia | Una sola copia operativa autorizada, sin traslado ni migración. Se observó OneDrive sin proceso activo, cero raíces registradas coincidentes y el estado con atributo `Archive`. La copia anterior de `USER` queda fuera de operación. |
| Permisos e integridad | Estado, variables y contrato ignorados por Git y propiedad del custodio. Heredan permisos para el custodio, SYSTEM, Administradores y dos SID sin resolución ni correspondencia con usuarios locales. Respaldo y plan con ACL exclusiva del custodio. Cifrado del volumen sin verificar. |
| Estado y respaldo | Antes y después del plan coincidieron el lineage, el serial `13` y SHA-256 `bdedcaf881f85e04e2318b37a63dbbe6d086017a20b476653a383122461b7050`. Sin bloqueo residual. |
| Identidad y red | `buenvecino-tf`, sesión `AssumedRole` en cuenta `********8899`, coincidente con `expected_account_id`. Región `us-east-2`, AZ `us-east-2a`. La lectura EC2 cotejó cuenta, identificador, CIDR y disponibilidad de la VPC. |
| Herramientas | AWS CLI `2.42.4` en el `PATH` heredado por `credential_process`. Terraform `1.17.2` y proveedor AWS `6.74.0`. `init -lockfile=readonly`, `fmt -check -recursive`, `validate`, `providers` y `state list` pasaron. Se listaron 12 recursos administrados y una fuente de datos. |
| Colisiones IAM | `NoSuchEntity` para `buenvecino-ec2-role`, `buenvecino-ec2-profile`, `buenvecino-ec2-objects` y `buenvecino-ec2-backups`. |
| Colisiones S3 | `HeadBucket` devolvió HTTP `404` para ambos nombres deterministas. La consulta no detectó colisiones ni recibió `403`. La lectura no reserva nombres y el código es genérico. [API HeadBucket](https://docs.aws.amazon.com/AmazonS3/latest/API/API_HeadBucket.html) |
| Plan privado | `terraform plan -input=false -detailed-exitcode -out=<ruta-privada>` devolvió `2`. Binario versionado por fecha bajo `infra/environments/demo/.terraform/c003b/`, ignorado por Git. SHA-256 `3896f603bc306cf057ff9d214c8ff18357f7bce71081c28bc6a68624dbc71195`. |
| Acciones | **21 altas, 0 modificaciones, 0 destrucciones y 0 reemplazos**. Las 12 direcciones de red quedaron en `no-op`. El refresco mostró `egress` en el SG y `route` en la tabla pública como atributos agregados, sin acciones de cambio. |
| Seguridad | Confirmados en el plan la confianza EC2, Instance Profile, anexo SSM, controles S3, `force_destroy = false` y Lifecycle de siete días para multipart incompleto sin expiración de vigentes. `prevent_destroy` se verificó en HCL. Las dos políticas IAM de datos y las dos políticas de bucket esperan ARN de AWS. Se verificaron las referencias en el plan y las acciones, prefijos y denegación TLS en el HCL validado. |
| Costos y retención | Se mantienen los escenarios estimados de S3 Standard del diseño. La conservación de siete días y cuatro semanas válidos depende de revisión de inventario. La limpieza y la recuperación efectiva quedan pendientes. [Estimación y retención](../../CLOUD-003-identidad-almacenamiento.md#finops) |
| MFA y autorización | AWS Builder ID pendiente de confirmación explícita. El plan pasa a revisión técnica. CLOUD-003C queda en **NO-GO** para aprovisionamiento hasta confirmar MFA y obtener autorización independiente. |

El JSON del plan se procesó en memoria. Las altas reales del plan coincidieron con el inventario de la tabla anterior, **7 IAM y 14 S3**. No hay altas de EC2, red, IAM Users ni Access Keys. Las dos políticas de datos se adjuntan al mismo rol y sus permisos se combinan. Las pruebas simuladas de CLOUD-003A se reutilizaron como evidencia dado que el HCL no cambió.
