# CLOUD-003 — Identidad y almacenamiento persistente de Demo

CLOUD-003 quedó cerrada. Con autorización explícita del operador, CLOUD-003C aplicó el plan de 21 altas IAM y S3 para la futura EC2 de Ohio. AWS confirmó los permisos y controles efectivos, la red conservó sus 12 recursos y el plan de convergencia devolvió cero acciones. El operador confirmó que el MFA de AWS Builder ID sigue sin configurar y autorizó una excepción interna temporal limitada a CLOUD-003. [Evidencias de validación](evidencias/cloud-003/validaciones.md) · [ADR 0006](../adrs/0006-iam-runtime-y-s3-persistente.md)

## Arquitectura

```mermaid
flowchart LR
    subgraph Host["Futura EC2 · us-east-2"]
        Backend["Backend · imágenes y comprobantes"]
        Backup["Job del host · pg_dump y restore aislado"]
        Agent["Agente SSM"]
        IMDS["IMDSv2 · credenciales temporales"]
    end
    Profile["IAM global · buenvecino-ec2-profile"]
    Role["buenvecino-ec2-role"]
    Objects["S3 privado · Objects"]
    Backups["S3 privado · Backups"]
    SSM["Systems Manager"]
    Profile --> Role
    Profile --> IMDS
    IMDS --> Backend & Backup & Agent
    Backend -->|TLS| Objects
    Backup -->|TLS| Backups
    Agent --> SSM
```

El rol admite únicamente el servicio EC2. Las dos políticas S3 propias y `AmazonSSMManagedInstanceCore` se asocian al mismo rol. Los buckets y las aplicaciones se mantienen en Ohio. El root Demo conserva las direcciones, módulos, outputs de red y backend local existentes. No se añaden endpoints, reglas de SG ni cómputo.

## Permisos efectivos

| Operación real | Acción IAM | Recurso | Justificación |
|---|---|---|---|
| Imágenes de producto y comprobantes privados | `s3:PutObject` | `Objects/productos/*`, `Objects/comprobantes/*` | `put_object` con SSE-S3. Las imágenes conservan la clave con ID, fecha y sufijo. El endpoint de comprobantes usa `comprobantes/venta_<id>_<ticket>.json`. |
| Consultar imagen o comprobante | `s3:GetObject` | Los mismos prefijos de Objects | `get_object` lee por clave. La utilidad opcional de URL firmada firma GET y no añade permisos. |
| Publicar dump verificado | `s3:PutObject` | `Backups/backups/daily/*`, `Backups/backups/weekly/*` | `s3api put-object` usa PUT único, AES256, SHA-256 y `If-None-Match: *`. El job obtiene la versión de la respuesta. |
| HEAD/GET al consultar la clave vigente | `s3:GetObject` | Los mismos prefijos de Backups | `head-object` obtiene tamaño, cifrado y metadatos. `get-object` descarga en la verificación y recuperación. |
| HEAD/GET con una versión explícita | `s3:GetObjectVersion` | Los mismos prefijos de Backups | `--version-id` permite cotejar el checksum o recuperar la versión exacta. El script recalcula hash y tamaño si el checksum remoto no es comparable. |
| Registro y canales SSM | `AmazonSSMManagedInstanceCore` | Recursos de servicio según política administrada | El agente se registra y mantiene los canales necesarios. Los permisos del operador para iniciar sesiones se gestionan aparte. |

La revisión de `s3.py`, servicios y rutas de productos y ventas, `backup.sh`, `backup-lib.sh`, `restore.sh` y `setup.sh` no encontró un flujo runtime que elimine o liste objetos, enumere versiones o utilice multipart. Se omite `DeleteObject` que figuraba en el handoff de INIT-001 porque el backend actual no llama a esa operación. El runtime carece también de acciones sobre buckets, borrado permanente, gestión de tags, IAM, `PassRole` y `AssumeRole` adicional. Un operador de recuperación que necesite descubrir claves o versiones requiere otra autorización, con acciones de bucket limitadas a los prefijos aprobados y lectura por versión sobre los objetos seleccionados. [Permisos API de S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-with-s3-policy-actions.html) · [Política SSM](https://docs.aws.amazon.com/aws-managed-policy/latest/reference/AmazonSSMManagedInstanceCore.html)

### Identidad compartida y CLOUD-004

Todo proceso que consiga credenciales del perfil a través de IMDS obtiene la unión de permisos. Un contenedor comprometido con acceso a IMDS podría leer o escribir en ambos buckets dentro de los prefijos autorizados, incluso recuperar dumps de Backups por versión. La separación de buckets reduce el alcance por tipo de dato y permite aplicar políticas de conservación independientes. Las variables de entorno orientan al código y no aíslan identidades.

CLOUD-004 debe exigir IMDSv2, comprobar quién alcanza IMDS desde el host y las redes Docker y evaluar Hop Limit 1 para el host y el valor necesario si se autoriza el acceso del backend desde un bridge. Restringir acceso a IMDS para contenedores que no lo necesitan y verificarlo desde cada red pertinente. Es viable aislar sesiones administrativas de recuperación con una identidad temporal separada sin añadir cómputo. El aislamiento real entre aplicación y job que operan con S3 requiere identidades distintas y un mecanismo de entrega y renovación. Evaluar su costo y operación antes de aprobar nuevos componentes. [Opciones IMDS](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configuring-instance-metadata-options.html)

## Controles S3 y retención

Los buckets se nombran `buenvecino-objects-demo-<sufijo>` y `buenvecino-backups-demo-<sufijo>`. El valor por defecto son 16 caracteres de un hash del espacio de nombres del proyecto, región e ID esperado de cuenta. Solo antes de la primera alta y ante una colisión confirmada se puede fijar `s3_bucket_suffix` en un archivo privado. El nombre no cambia por ejecución. Los recursos etiquetables conservan las seis etiquetas del proyecto. Los planes y nombres concretos se conservan por el canal privado.

Cada bucket aplica Block Public Access en sus cuatro opciones, Bucket Owner Enforced con ACL deshabilitadas, versionamiento, SSE-S3 `AES256` y una política de solo denegación sobre el bucket y sus objetos cuando `aws:SecureTransport` es falso. Las llamadas autorizadas por HTTPS conservan sus permisos de identidad. El diseño usa buckets de propósito general sin website, replicación ni KMS del cliente.

- **Vigentes.** La aplicación conserva imágenes y comprobantes. Backup usa claves únicas bajo `backups/daily/AAAA-MM-DD/` y `backups/weekly/AAAA-Www/`. La marca semanal es local al host y se actualiza tras verificar la publicación. Preservar un punto válido por cada uno de los siete días y cuatro semanas exitosos más recientes. Los scripts no reciclan slots ni eliminan objetos, por lo que implementar esa selección exige un inventario operativo. Hasta aprobar un mecanismo separado, se conservan todos los objetos vigentes. Evaluar clasificación manual por prefijo y etiqueta de elegibilidad solo después de verificar que el punto queda fuera de la ventana de recuperación.
- **Multipart incompleto.** Lifecycle lo aborta a los siete días en ambos buckets. Actualmente la aplicación y los respaldos usan cargas directas. Para dumps, comprobar el límite de PUT único y dimensionar disco antes de ejecutar las pruebas reales.
- **Versiones no vigentes.** La ventana inicial propuesta es de 30 días, deshabilitada por defecto. Activarla solo después de verificar restauración por versión, inventario de puntos protegidos y costos. Esta regla no reduce por sí sola el número de dumps con claves únicas.
- **Marcadores de eliminación.** Evaluar la limpieza de marcadores caducados si se aprueba un flujo de eliminación. La limpieza actual evita expirar marcadores u objetos vigentes. [Lifecycle de S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/intro-lifecycle-rules.html) · [Contrato de respaldo de INIT-005](../devops/INIT-005-automatizacion-continuidad.md#exportación-integridad-y-conservación)

### Protección, recuperación y CLOUD-008

`force_destroy = false` evita el vaciado automático por Terraform. `prevent_destroy = true` bloquea un plan que borre o reemplace cualquiera de los dos buckets, incluido el desmantelamiento general, mientras el recurso siga declarado. El control de Terraform no cubre eliminaciones fuera de Terraform ni la retirada del bloque de configuración.

Para CLOUD-008, separar el apagado reversible de cómputo del desmantelamiento. Antes de retirar infraestructura, mantener ambos buckets y exportar los respaldos autorizados por clave y versión. Cotejar tamaño y SHA-256, restaurar en el destino aislado previsto por `restore.sh` y registrar custodio, RPO/RTO y alcance. La purga final requiere aprobación de datos, revisión de versiones y marcadores y una ventana separada. Evaluar un estado independiente para almacenamiento para reducir acoplamiento. Cualquier migración futura exige un procedimiento aprobado y un único estado operativo. [Protección de Terraform](https://developer.hashicorp.com/terraform/language/meta-arguments/lifecycle#prevent_destroy)

## Integración DevOps y CLOUD-005

El backend usa `AWS_REGION=us-east-2`, `FILE_STORAGE_MODE=s3` y `AWS_S3_OBJECTS_BUCKET` desde `objects_bucket_name`. El job del host toma `AWS_REGION` y `AWS_S3_BACKUP_BUCKET` desde `backups_bucket_name` en su entorno dedicado. Los clientes utilizan credenciales temporales del Instance Profile. La transacción de caja conserva su ruta actual y un endpoint separado genera el comprobante. Terraform solo entrega nombres y ARN.

El contrato privado v1 contiene `access.instance_profile_arn` a partir de `ec2_instance_profile_arn`, `s3.backup_lab_bucket` a partir de `backups_bucket_name` y los campos de región, bloqueo público, cifrado, versionamiento y Lifecycle verificados en AWS. El esquema carece de campos para el rol y Objects. Sus nombres y ARN se consultan en las salidas de Terraform desde la estación autorizada. CLOUD-005 comprobará PUT/HEAD/GET por clave y versión, denegaciones fuera del prefijo, checksum y restauración aislada desde la EC2 autorizada, usando fixtures aprobados. [Contrato AWS](../../infra/aws/README.md) · [Handoff DevOps](../devops/INIT-001-handoff-produccion.md)

## FinOps

Estimación mensual de referencia en USD para S3 Standard en Ohio. Se usa USD 0,023/GiB-mes, USD 0,005 por 1.000 PUT o LIST y USD 0,0004 por 1.000 GET o HEAD. El supuesto por escenario es almacenamiento vigente agregado de 1, 5 o 10 GiB, con un 10 % adicional de versiones no vigentes, 1.000 PUT, 100 LIST administrativos y 1.000 GET/HEAD en el mes. El costo de solicitudes con esos supuestos es USD 0,0059. [Tarifas S3](https://aws.amazon.com/s3/pricing/) · [Catálogo oficial regional de Ohio](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonS3/current/us-east-2/index.json)

| GiB vigentes | GiB en versiones no vigentes | Almacenamiento USD/mes | Almacenamiento y solicitudes USD/mes |
|---:|---:|---:|---:|
| 1 | 0,1 | 0,0253 | 0,0312 |
| 5 | 0,5 | 0,1265 | 0,1324 |
| 10 | 1,0 | 0,2530 | 0,2589 |

Si los once puntos protegidos fueran dumps distintos del mismo tamaño, ocuparían once veces el tamaño medio de un dump, además de duplicados, puntos aún no revisados y versiones. La transferencia S3↔EC2 dentro de Ohio no tiene cargo de transferencia de S3. La salida a Internet, el tráfico entre regiones y la salida del backend a usuarios siguen las tarifas aplicables. La importación desde Supabase puede tener cargos de su proveedor. Estos escenarios excluyen impuestos, créditos, cómputo, EBS e IPv4. Detener EC2 conserva S3 y sus cargos de almacenamiento. [Facturación y transferencia S3](https://aws.amazon.com/s3/faqs/#Billing)

## Custodia y plan real de CLOUD-003B

El operador ratificó el checkout actual de `JENNIFER` como única copia operativa autorizada. La referencia histórica a OneDrive en la ruta no corresponde a una raíz activamente sincronizada. La inspección local encontró cero raíces registradas coincidentes, ningún proceso OneDrive en ejecución y un archivo de estado ordinario con atributo `Archive`. No hubo traslado ni migración. La copia anterior de `USER`, si se conserva, queda fuera de operación. Mantener un solo operador y el bloqueo local de Terraform.

Durante CLOUD-003B, el estado y el respaldo privado conservaron SHA-256, lineage y serial 13. El plan y los respaldos privados mantienen ACL exclusiva del custodio. En CLOUD-003C se guardaron las ACL originales y se retiraron únicamente las dos entradas heredadas con SID no resueltos del estado, las variables y el contrato. Las entradas del custodio, SYSTEM y Administradores se preservaron. El cifrado del volumen sigue sin verificar. [Política de custodia CLOUD-002](CLOUD-002-infraestructura-redes.md#custodia-y-recuperación)

Las lecturas IAM devolvieron `NoSuchEntity` para el rol, el perfil y las dos políticas propias. Los dos nombres S3 devolvieron HTTP `404` en `HeadBucket`. La consulta no detectó colisión y tampoco reserva nombres. AWS puede devolver códigos genéricos para esta API. [Comportamiento de HeadBucket](https://docs.aws.amazon.com/AmazonS3/latest/API/API_HeadBucket.html)

El plan de CLOUD-003B obtuvo código `2` con 7 altas IAM y 14 S3. Los atributos agregados `egress` del SG y `route` de la tabla pública aparecieron en el refresco. Las 12 direcciones quedaron en `no-op`. Cuatro documentos de políticas quedaban calculados hasta conocer los ARN de AWS. En CLOUD-003C se verificaron los cuatro documentos efectivos mediante consultas de lectura. [Inventario y controles del plan](evidencias/cloud-003/validaciones.md#cloud-003b--plan-real)

## Cierre de CLOUD-003C y handoff

El operador autorizó aplicar el binario revisado y el saneamiento de ACL. El apply devolvió código `0` con 21 altas. El plan utilizado se conserva como evidencia privada de una operación ya ejecutada. El estado pasó al serial `35` con 33 instancias administradas, mantuvo el lineage y se respaldó fuera del repositorio. El plan de convergencia devolvió código `0` con cero altas, cambios y destrucciones.

En AWS se verificó el rol `buenvecino-ec2-role`, el perfil `buenvecino-ec2-profile` y las tres asociaciones previstas. Las dos políticas de datos limitan las operaciones a sus buckets y prefijos. Los dos buckets privados quedaron en Ohio con SSE-S3, versionamiento, bloqueo público completo, Bucket Owner Enforced, denegación de transporte inseguro y aborto de multipart incompleto a los siete días. Se preservaron `prevent_destroy` y `force_destroy = false`. La red existente mantuvo su configuración, con cero ingress y egress TCP/443 y TCP/5432. La cuenta conserva la VPC predeterminada separada.

CLOUD-004 puede preparar una EC2 bajo demanda `t3.small`, sujeta a disponibilidad y elegibilidad, AMD64, Ubuntu Server 24.04 LTS y EBS `gp3` cifrado de 30 GiB. Reutilizar la red y el Instance Profile existentes, SSM como acceso previsto, IMDSv2 obligatorio y ausencia de SSH público y Access Keys. Evaluar el Hop Limit y probar el alcance efectivo de IMDS desde Docker. El rol compartido entrega a sus consumidores la unión de permisos. La eventual EC2 requiere autorización propia.

Consultar en privado `ec2_role_name`, `ec2_role_arn`, `ec2_instance_profile_name`, `ec2_instance_profile_arn` y los cuatro outputs de nombres y ARN de S3. El backend usará `AWS_REGION=us-east-2`, `FILE_STORAGE_MODE=s3` y `AWS_S3_OBJECTS_BUCKET` desde `objects_bucket_name`. El job del host usará `AWS_S3_BACKUP_BUCKET` desde `backups_bucket_name` en su entorno dedicado. Quedan pendientes la conectividad SSM, las pruebas de permisos desde EC2, la recuperación con fixtures y la política operativa de limpieza. CLOUD-003C solo aprovisionó IAM y los dos buckets. Detener una futura EC2 conservará S3 y sus posibles cargos. [Evidencias de cierre](evidencias/cloud-003/validaciones.md#cloud-003c--aprovisionamiento-y-cierre)
