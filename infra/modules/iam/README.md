# IAM para Demo

El módulo crea `buenvecino-ec2-role` y `buenvecino-ec2-profile`. La confianza admite exclusivamente `ec2.amazonaws.com`. Al rol se adjuntan dos políticas propias de S3 y la política administrada `AmazonSSMManagedInstanceCore`. El perfil entrega credenciales temporales cuando CLOUD-004 lo asocia al host y exige IMDSv2.

| Entrada | Uso |
|---|---|
| `bucket_arns` | ARN distintos de Objects y Backups, entregados por el módulo de almacenamiento. |
| `tags` | Etiquetas obligatorias de Demo y etiquetas adicionales aprobadas. |

| Política | Acciones | Recurso |
|---|---|---|
| Objects | `s3:PutObject`, `s3:GetObject` | `productos/*` y `comprobantes/*` del bucket Objects. |
| Backups | `s3:PutObject`, `s3:GetObject`, `s3:GetObjectVersion` | `backups/daily/*` y `backups/weekly/*` del bucket Backups. |
| SSM | Permisos de nodo y canales de Systems Manager | Alcance definido por la política administrada de AWS. |

El perfil comparte la unión de permisos. Antes de activar el acceso desde Docker, validar IMDSv2 y el alcance de red de los contenedores con el Hop Limit elegido. La revisión de configuración de buckets y el inventario de versiones corresponden a una identidad administrativa o de recuperación autorizada. [Matriz de integración y riesgos](../../../docs/cloud/CLOUD-003-identidad-almacenamiento.md) · [Política administrada SSM](https://docs.aws.amazon.com/aws-managed-policy/latest/reference/AmazonSSMManagedInstanceCore.html)
