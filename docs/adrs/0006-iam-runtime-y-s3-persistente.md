# ADR 0006 — IAM runtime y S3 persistente de Demo

**Estado.** Decisión implementada y verificada en AWS durante CLOUD-003C. El rol y los dos buckets están disponibles para la futura EC2. El uso desde la instancia y la recuperación con fixtures quedan para CLOUD-004/005.

## Contexto

La futura EC2 de Ohio ejecutará el backend y el respaldo del host. El backend escribe y lee imágenes y comprobantes por clave. Los scripts de respaldo publican y recuperan dumps por clave y versión. La política de recuperación exige siete días y cuatro semanas con puntos válidos. El entorno conserva el backend Terraform local y los recursos de red de CLOUD-002.

## Decisión

- Entregar credenciales temporales con un Instance Profile y un rol que confía en EC2. Adjuntar permisos de Objects, Backups y Systems Manager. Conceder únicamente las acciones S3 comprobadas en los prefijos de cada flujo.
- Usar dos buckets privados S3 Standard en Ohio, con cifrado SSE-S3, versionamiento, propiedad del bucket, bloqueo público y TLS. Protegerlos en Terraform contra reemplazo y destrucción mientras persista la configuración del recurso.
- Conservar los objetos vigentes. Configurar el aborto de multipart incompletos y dejar la ventana de 30 días para versiones no vigentes deshabilitada hasta validar recuperación y costos.
- Mantener el almacenamiento en el estado Demo. Evaluar el desacoplamiento del estado persistente al diseñar CLOUD-008 mediante una decisión y una migración aprobadas por separado.

## Consecuencias

El perfil compartido reduce componentes y costos. Una identidad de runtime comprometida puede ejercer los permisos de ambos flujos y los permisos de nodo de SSM. Los nombres de buckets, prefijos y variables separan datos y configuración. El aislamiento efectivo requiere credenciales distintas y controlar su entrega. CLOUD-004 validará IMDSv2 y el acceso desde el host y contenedores. CLOUD-005 verificará operaciones permitidas y rechazadas, descarga por versión y restauración con datos de laboratorio.

El apagado de cómputo conserva los datos y sus costos. Un desmantelamiento posterior debe preservar los buckets y sus evidencias de restauración hasta que el custodio autorice la purga. [Diseño, matriz y procedimiento](../cloud/CLOUD-003-identidad-almacenamiento.md)
