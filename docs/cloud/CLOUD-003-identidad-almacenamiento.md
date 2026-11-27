# CLOUD-003 — Identidad y almacenamiento persistente de Demo

CLOUD-003A implementa IAM y S3 para la futura EC2 de Ohio. CLOUD-003B queda bloqueada mientras el estado activo permanezca en el checkout bajo OneDrive. CLOUD-003C requiere autorización independiente. [Evidencias de validación](evidencias/cloud-003/validaciones.md) · [ADR 0006](../adrs/0006-iam-runtime-y-s3-persistente.md)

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

Tras el aprovisionamiento autorizado y la verificación efectiva, el contrato v1 recibirá `access.instance_profile_arn` de `ec2_instance_profile_arn` y `s3.backup_lab_bucket` de `backups_bucket_name` si corresponde al bucket autorizado para pruebas. Completar `s3.region`, `block_public_access`, `encryption`, `versioning` y `lifecycle_reviewed` con lecturas de configuración. v1 carece de campo Objects. Entregar su nombre mediante las variables separadas de DevOps. CLOUD-005 comprobará PUT/HEAD/GET por clave y versión, denegaciones fuera del prefijo, checksum y restauración aislada desde la EC2 autorizada, usando fixtures aprobados. [Contrato AWS](../../infra/aws/README.md) · [Handoff DevOps](../devops/INIT-001-handoff-produccion.md)

## FinOps

Estimación mensual de referencia en USD para S3 Standard en Ohio. Se usa USD 0,023/GiB-mes, USD 0,005 por 1.000 PUT o LIST y USD 0,0004 por 1.000 GET o HEAD. El supuesto por escenario es almacenamiento vigente agregado de 1, 5 o 10 GiB, con un 10 % adicional de versiones no vigentes, 1.000 PUT, 100 LIST administrativos y 1.000 GET/HEAD en el mes. El costo de solicitudes con esos supuestos es USD 0,0059. [Tarifas S3](https://aws.amazon.com/s3/pricing/) · [Catálogo oficial regional de Ohio](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonS3/current/us-east-2/index.json)

| GiB vigentes | GiB en versiones no vigentes | Almacenamiento USD/mes | Almacenamiento y solicitudes USD/mes |
|---:|---:|---:|---:|
| 1 | 0,1 | 0,0253 | 0,0312 |
| 5 | 0,5 | 0,1265 | 0,1324 |
| 10 | 1,0 | 0,2530 | 0,2589 |

Si los once puntos protegidos fueran dumps distintos del mismo tamaño, ocuparían once veces el tamaño medio de un dump, además de duplicados, puntos aún no revisados y versiones. La transferencia S3↔EC2 dentro de Ohio no tiene cargo de transferencia de S3. La salida a Internet, el tráfico entre regiones y la salida del backend a usuarios siguen las tarifas aplicables. La importación desde Supabase puede tener cargos de su proveedor. Estos escenarios excluyen impuestos, créditos, cómputo, EBS e IPv4. Detener EC2 conserva S3 y sus cargos de almacenamiento. [Facturación y transferencia S3](https://aws.amazon.com/s3/faqs/#Billing)

## Custodia y plan real de CLOUD-003B

El estado local sigue en la raíz sincronizada de OneDrive. Sincronización y bloqueo de Terraform operan de forma independiente. Una copia sincronizada puede propagarse o divergir mientras otra estación opera. El respaldo privado permite recuperar, pero no sirve como estado operativo. El cifrado de volumen sigue sin verificar. MFA de AWS Builder ID permanece pendiente de confirmación y separado del MFA de root.

Procedimiento para una ventana futura con autorización específica del custodio:

1. Acordar exclusividad en `JENNIFER`, retirar de operación las copias de `USER` y la copia sincronizada, verificar que no haya locks ni procesos Terraform escribiendo y guardar un respaldo independiente con ACL restringida. Registrar SHA-256, lineage, serial y direcciones sin divulgar valores privados.
2. Preparar un checkout revisado bajo, por ejemplo, `$env:USERPROFILE/CloudAdmin/BuenVecino`. Verificar que quede fuera de las raíces de sincronización y de enlaces de redirección. Conservar el backend local, restringir la ACL del destino y comprobar que su ruta de estado esté vacía. Reconstituir las entradas privadas de Demo desde el canal autorizado. Utilizar la sesión propia de `JENNIFER`.
3. Copiar el estado activo al destino con creación exclusiva, verificar coincidencia de hash, lineage, serial, ACL e inventario y mantener el origen en cuarentena. Validar la recuperación a partir del respaldo en un directorio aislado. Abrir la operación en el destino solo tras verificar la copia y retirar el origen del uso operativo. Ante una diferencia, detenerse y conservar ambas copias para revisar.
4. Si se elige reubicar solo el archivo de backend en vez del checkout, acordar primero una configuración privada, el método de migración y el control de bloqueos. Validar origen y destino antes y después, mantener una ruta canónica y preservar el respaldo. Ninguna opción se ejecutó en CLOUD-003A.
5. En la futura estación operativa, cotejar STS con la cuenta aprobada, verificar Ohio y consultar en lectura los nombres y recursos IAM/S3 candidatos. Si los nombres colisionan o AWS niega una consulta, detenerse y registrar el hallazgo. Con las precondiciones aprobadas, guardar el plan en una ubicación privada, analizar `terraform show -json` en memoria y verificar que las 12 direcciones de red sean `no-op`. Aceptar para revisión únicamente altas IAM/S3 y cero cambios, destrucciones o reemplazos. No desplegar desde esa revisión. [Política de custodia CLOUD-002](CLOUD-002-infraestructura-redes.md#custodia-y-recuperación)
