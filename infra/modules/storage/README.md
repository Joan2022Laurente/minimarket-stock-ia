# S3 persistente para Demo

El módulo crea dos buckets de propósito general con nombres `buenvecino-{objects,backups}-demo-<sufijo>`. Demo suministra un sufijo determinista por cuenta, región y entorno. Si una consulta autorizada detecta colisión antes del alta, fijar un sufijo alternativo en la configuración privada y volver a revisar el plan. Los nombres son persistentes.

Ambos buckets activan los cuatro controles de Block Public Access, Bucket Owner Enforced, versionamiento, SSE-S3 con AES256 y la denegación de solicitudes sin TLS. `force_destroy = false` evita el vaciado por Terraform. `prevent_destroy = true` rechaza planes de borrado y reemplazo mientras el bloque de recurso permanezca en la configuración.

Lifecycle aborta multipart incompletos después de siete días. Los flujos vigentes usan PUT único. La variable `noncurrent_expiration_days` permite habilitar una ventana de 30 días o más después de validar recuperación y costos. Por defecto se conservan todas las versiones. Los marcadores caducados quedan para evaluación cuando exista un flujo de eliminación aprobado.

Los respaldos usan claves únicas. La conservación de siete días válidos y cuatro semanas válidas requiere revisar inventario y verificar reemplazos antes de una futura limpieza. [Política de retención, costos y recuperación](../../../docs/cloud/CLOUD-003-identidad-almacenamiento.md)
