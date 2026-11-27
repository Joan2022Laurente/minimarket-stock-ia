# CLOUD-004 a CLOUD-008 — Evidencia de preparación

## EC2 y custodia

- Branch `infra/aws-demo`, base `883848b`, Terraform 1.17.2 y proveedor AWS 6.74.0. STS cotejó la sesión temporal `buenvecino-tf` con `expected_account_id` en la cuenta `********8899`.
- AWS ofreció `t3.small` en `us-east-2a` y reportó elegibilidad Free Tier de la AMI y tipo. Canonical publicó la AMI AMD64 fijada en el parámetro público de Ubuntu 24.04 para EBS gp3. El inventario de la VPC de Demo no encontró EC2 activas.
- `fmt -check`, `validate` y una prueba Terraform de cómputo con proveedor simulado pasaron. Se usó el lockfile existente y un entorno de prueba sin estado activo.
- Plan protegido `cloud-004-20261127T193035748Z.tfplan`, SHA-256 `28c7c84fea93350290b9a768697e5891f3d95be1223f28019c66c81c97cc5a85`. Código `2`, una EC2 con el EBS raíz integrado, 33 recursos en `no-op`, 0 cambios y 0 destrucciones.
- Estado operativo preservado con serial `35` y SHA-256 `c85b3bbe8a713a029ac06ac3a4e1b2a7f40922636fcd0cf48928663afb285369`. Respaldo privado de CLOUD-003 conservado. Sin bloqueo residual observado.
- El operador aprobó la excepción interna temporal de MFA de AWS Builder ID para la demostración privada. El MFA permanece sin configurar.

## Aplicación y automatización

- Compose se validó estructuralmente con siete servicios y solo tres puertos de loopback. El perfil privado conserva el modo de producción con PostgreSQL y S3. La conexión y las credenciales reales siguen pendientes de configuración en el host.
- El validador del helper aceptó la configuración sintética correcta y rechazó cuatro casos: puerto en todas las interfaces, rol administrativo, TLS sin `verify-full` y almacenamiento local.
- Se construyeron localmente ambas imágenes Linux AMD64 desde la revisión `883848bf0f0dbc35045557337648d332b548fe3d` y se verificó su carga desde un paquete privado. `images-883848bf0f0d-amd64.tar` tiene SHA-256 `99ed2bfde8abe1ce280a92a5bc428529ffb9a4dccf3de44e97b41545e5501e36`. `images.lock.json` conserva los identificadores OCI para cotejo en la EC2. Los archivos permanecen fuera de Git, bajo la carpeta privada del plan.
- En contenedores locales aislados, el backend con fixtures devolvió HTTP `200` en `/health` y `/ready`, y el frontend entregó su página inicial. Las pruebas cubren el arranque de las imágenes, sin acreditar Supabase, persistencia ni acceso en AWS.
- Pasaron la sintaxis PowerShell y Bash. `cloud.ps1 status` confirmó mediante lecturas reales que la EC2 aún no existe y que los buckets tienen outputs. `cloud.ps1 destroy` ejecutó solamente el plan de revisión y respetó `prevent_destroy`.
- El complemento Session Manager no está instalado en Windows. El instalador oficial requiere una sesión administrativa. El túnel de demostración queda pendiente. [Instalación oficial](https://docs.aws.amazon.com/systems-manager/latest/userguide/install-plugin-windows.html)

## Aprovisionamiento autorizado

- El operador autorizó el plan por su nombre y SHA-256, y reiteró la excepción temporal de MFA para la demostración privada. Apply código `0`: **1 alta, 0 cambios y 0 destrucciones**.
- Se verificaron `running`, ambos status checks `ok`, SSM `Online`, EBS gp3 cifrado de 30 GiB, perfil IAM, IMDSv2 con Hop Limit 2 e ingress vacío. Los 33 identificadores y outputs previos se conservaron.
- Estado **34 recursos**, serial **37**, lineage conservado, sin lock. Respaldo privado `terraform-20261127T195257194Z.tfstate` coincide con SHA-256 `442909acf814c5ab220d7293cfa6fef43f7e904d61d2c37b57653c8205f3b725`. ACL revisadas.
- Convergencia código `0`, **0 altas, 0 cambios y 0 destrucciones**. Contrato v1 actualizado con valores efectivos de EC2/EBS, IPv4 e IMDSv2. `contract-only` dio código `3` con EBS, red, acceso y S3 en PASS. Disco mínimo de aplicación, DNS, Supabase y GHCR quedan pendientes.

## Host, transferencia y monitoreo

- Bootstrap SSM en Ubuntu 24.04 AMD64. apt no ofreció AWS CLI. La recuperación verificó la firma oficial del instalador y dejó AWS CLI `2.42.5`, Docker `29.10.1`, Compose `v5.8.1` y cliente PostgreSQL `16.15`. Al inicio se observaron 26 485 MiB de disco libre.
- Dos objetos de transferencia privada SSE-S3 conservan los artefactos sin secretos. Desde EC2 se cotejaron los hashes, se instaló el directorio de despliegue y se cargaron las imágenes existentes. Ambas coincidieron con los identificadores OCI y la revisión aprobados. La limpieza de objetos de transferencia requiere una decisión separada.
- El perfil de EC2 pasó PUT/GET de Objects, PUT/GET por versión de Backups y denegación de listado con datos sintéticos. No se ampliaron permisos.
- Grafana y Prometheus respondieron HTTP 200 en los endpoints locales de salud. Grafana, Prometheus, cAdvisor y Node Exporter están en ejecución mediante Compose privado. Se observaron 1 905 MiB de RAM total y 1 244 MiB disponibles al iniciar el monitoreo.
- `cloud.ps1 status -ServiceChecks -ApproveWrite` confirmó EC2 `running`, SSM `Online`, los cuatro contenedores de monitoreo y 24 GiB libres. Prometheus confirmó Node Exporter y cAdvisor en `up` y FastAPI en `down`. Caddy y FastAPI siguen pendientes del entorno definitivo de aplicación.
- Los DSN del `.env` actual no cumplen el rol ni TLS de producción. El esquema de Supabase queda pendiente de inspección con las credenciales del proyecto. La aplicación, DNS/HTTPS, pruebas de venta y roles, backup/restore de PostgreSQL y ciclos EC2 start/stop siguen **NOT RUN**. Se dejó la instancia en ejecución para la demostración.
